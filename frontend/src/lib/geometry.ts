import type { GeometryPoint } from "../api";

export type LatLng = [number, number];

function lerp(a: number, b: number, f: number) {
  return a + (b - a) * f;
}

/** Index of the last point whose value at `col` is <= x (binary search). */
function lastAtOrBefore(points: GeometryPoint[], col: 2 | 3, x: number): number {
  let lo = 0;
  let hi = points.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (points[mid][col] <= x) lo = mid;
    else hi = mid - 1;
  }
  return lo;
}

/** Position along the route at a measure (col 2 = miles, col 3 = seconds). */
export function pointAt(points: GeometryPoint[], col: 2 | 3, x: number): LatLng {
  if (x <= points[0][col]) return [points[0][0], points[0][1]];
  const last = points[points.length - 1];
  if (x >= last[col]) return [last[0], last[1]];
  const i = lastAtOrBefore(points, col, x);
  const a = points[i];
  const b = points[i + 1];
  const span = b[col] - a[col];
  const f = span > 0 ? (x - a[col]) / span : 0;
  return [lerp(a[0], b[0], f), lerp(a[1], b[1], f)];
}

/** Miles covered after `seconds` of driving. */
export function milesAtTime(points: GeometryPoint[], seconds: number): number {
  if (seconds <= 0) return 0;
  const last = points[points.length - 1];
  if (seconds >= last[3]) return last[2];
  const i = lastAtOrBefore(points, 3, seconds);
  const a = points[i];
  const b = points[i + 1];
  const span = b[3] - a[3];
  return lerp(a[2], b[2], span > 0 ? (seconds - a[3]) / span : 0);
}

/** The part of the route between two mile marks, with exact end points. */
export function sliceByMiles(points: GeometryPoint[], startMi: number, endMi: number): LatLng[] {
  const out: LatLng[] = [pointAt(points, 2, startMi)];
  for (const p of points) {
    if (p[2] > startMi && p[2] < endMi) out.push([p[0], p[1]]);
  }
  out.push(pointAt(points, 2, endMi));
  return out;
}
