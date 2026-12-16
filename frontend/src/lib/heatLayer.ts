import L from "leaflet";
import { scoreToRgb } from "./risk";

/**
 * Continuous risk heatmap drawn on a canvas.
 *
 * Input is the backend's corridor grid: a lattice of points (cell_deg apart)
 * with one risk score per point. Every screen pixel takes a Gaussian-weighted
 * average of nearby grid scores (kernel smoothing), so the field has no
 * bull's-eyes or hard cell edges. Opacity follows the total kernel weight,
 * which falls off smoothly past the outermost grid points, so the corridor
 * edge is soft instead of a row of discs.
 *
 * Weights depend only on the map view, so they are built once per pan/zoom.
 * Moving the time slider only re-mixes colours, which keeps scrubbing smooth.
 * It renders at 1/SCALE resolution and lets the browser upscale with smoothing.
 */
const SCALE = 4;
const MIN_ALPHA = 0.16;
const MAX_ALPHA = 0.62;

export class RiskHeatLayer extends L.Layer {
  private map?: L.Map;
  private canvas?: HTMLCanvasElement;
  private small = document.createElement("canvas");
  private points: [number, number][] = [];
  private cellDeg = 0.5;
  private values = new Float32Array(0);

  // Per-view cache: pixel k uses idx/wts[offsets[k] .. offsets[k+1]).
  private w = 0;
  private h = 0;
  private offsets = new Int32Array(0);
  private idx = new Int32Array(0);
  private wts = new Float32Array(0);
  private alpha = new Float32Array(0);

  constructor() {
    super();
    // L.Layer has no initialize(), so options passed to super() are ignored.
    L.Util.setOptions(this, { pane: "heat" });
  }

  setData(points: [number, number][], cellDeg: number): this {
    this.points = points;
    this.cellDeg = cellDeg;
    if (this.map) this.reset();
    return this;
  }

  setValues(values: ArrayLike<number>): this {
    this.values = Float32Array.from(values);
    if (this.map) this.paint();
    return this;
  }

  onAdd(map: L.Map): this {
    this.map = map;
    this.canvas = L.DomUtil.create("canvas", "risk-heat leaflet-zoom-hide");
    this.getPane()!.appendChild(this.canvas);
    map.on("moveend resize", this.reset, this);
    this.reset();
    return this;
  }

  onRemove(map: L.Map): this {
    map.off("moveend resize", this.reset, this);
    if (this.canvas) L.DomUtil.remove(this.canvas);
    this.canvas = undefined;
    this.map = undefined;
    return this;
  }

  private reset(): void {
    const map = this.map;
    const canvas = this.canvas;
    if (!map || !canvas) return;
    const size = map.getSize();
    L.DomUtil.setPosition(canvas, map.containerPointToLayerPoint([0, 0]));
    canvas.width = size.x;
    canvas.height = size.y;
    canvas.style.width = `${size.x}px`;
    canvas.style.height = `${size.y}px`;
    this.buildWeights(map, size);
    this.paint();
  }

  private buildWeights(map: L.Map, size: L.Point): void {
    const w = Math.ceil(size.x / SCALE);
    const h = Math.ceil(size.y / SCALE);
    this.w = w;
    this.h = h;

    // Grid spacing in small-canvas pixels (north-south, at the view centre).
    const c = map.getCenter();
    const a = map.latLngToContainerPoint(c);
    const b = map.latLngToContainerPoint([c.lat + this.cellDeg, c.lng]);
    const cell = Math.max(Math.abs(b.y - a.y) / SCALE, 0.5);
    const sigma = 0.6 * cell;
    const reach = 2.0 * cell;
    // Inside the corridor the summed weight is about 2.3; on its edge about half that.
    const fadeLow = 0.3;
    const fadeHigh = 1.1;

    // Project points and bucket them by `reach` so each pixel checks 3x3 buckets.
    const n = this.points.length;
    const px = new Float32Array(n);
    const py = new Float32Array(n);
    const buckets = new Map<number, number[]>();
    const key = (bx: number, by: number) => bx * 100003 + by;
    for (let i = 0; i < n; i++) {
      const p = map.latLngToContainerPoint(this.points[i]);
      px[i] = p.x / SCALE;
      py[i] = p.y / SCALE;
      if (px[i] < -reach || py[i] < -reach || px[i] > w + reach || py[i] > h + reach) continue;
      const k = key(Math.floor(px[i] / reach), Math.floor(py[i] / reach));
      const list = buckets.get(k);
      if (list) list.push(i);
      else buckets.set(k, [i]);
    }

    const offsets = new Int32Array(w * h + 1);
    const alpha = new Float32Array(w * h);
    const idx: number[] = [];
    const wts: number[] = [];
    const reach2 = reach * reach;
    const twoSigma2 = 2 * sigma * sigma;

    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const k = y * w + x;
        offsets[k] = idx.length;
        const cx = x + 0.5;
        const cy = y + 0.5;
        const bx = Math.floor(cx / reach);
        const by = Math.floor(cy / reach);
        let sum = 0;
        const start = idx.length;
        for (let dx = -1; dx <= 1; dx++) {
          for (let dy = -1; dy <= 1; dy++) {
            const list = buckets.get(key(bx + dx, by + dy));
            if (!list) continue;
            for (const i of list) {
              const ex = px[i] - cx;
              const ey = py[i] - cy;
              const d2 = ex * ex + ey * ey;
              if (d2 > reach2) continue;
              const wt = Math.exp(-d2 / twoSigma2);
              idx.push(i);
              wts.push(wt);
              sum += wt;
            }
          }
        }
        if (sum > 0) {
          for (let j = start; j < idx.length; j++) wts[j] /= sum;
          const t = Math.min(Math.max((sum - fadeLow) / (fadeHigh - fadeLow), 0), 1);
          alpha[k] = t * t * (3 - 2 * t); // smoothstep
        }
      }
    }
    offsets[w * h] = idx.length;
    this.offsets = offsets;
    this.alpha = alpha;
    this.idx = Int32Array.from(idx);
    this.wts = Float32Array.from(wts);
  }

  private paint(): void {
    const canvas = this.canvas;
    if (!canvas || !this.w || !this.h) return;
    const { w, h, offsets, idx, wts, alpha, values } = this;
    this.small.width = w;
    this.small.height = h;
    const sctx = this.small.getContext("2d")!;
    const img = sctx.createImageData(w, h);
    const data = img.data;
    if (values.length === this.points.length) {
      for (let k = 0; k < w * h; k++) {
        const a = alpha[k];
        if (a <= 0) continue;
        let v = 0;
        for (let j = offsets[k]; j < offsets[k + 1]; j++) v += wts[j] * values[idx[j]];
        const [r, g, b] = scoreToRgb(v);
        const o = k * 4;
        data[o] = r;
        data[o + 1] = g;
        data[o + 2] = b;
        data[o + 3] = 255 * a * (MIN_ALPHA + (MAX_ALPHA - MIN_ALPHA) * Math.min(v / 3, 1));
      }
    }
    sctx.putImageData(img, 0, 0);
    const ctx = canvas.getContext("2d")!;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(this.small, 0, 0, w * SCALE, h * SCALE);
  }
}

/** Scores for a fractional hour, blended between the two surrounding hourly frames. */
export function framesAt(values: number[][], hour: number): Float32Array {
  const last = values.length - 1;
  const hClamped = Math.min(Math.max(hour, 0), last);
  const h0 = Math.floor(hClamped);
  const h1 = Math.min(h0 + 1, last);
  const f = hClamped - h0;
  const a = values[h0];
  const b = values[h1];
  const out = new Float32Array(a.length);
  for (let i = 0; i < a.length; i++) out[i] = a[i] + (b[i] - a[i]) * f;
  return out;
}
