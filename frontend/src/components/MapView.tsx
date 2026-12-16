import L from "leaflet";
import { memo, useEffect, useMemo, useRef } from "react";
import { CircleMarker, MapContainer, Marker, Polyline, Popup, TileLayer, Tooltip, useMap } from "react-leaflet";
import type { Checkpoint, Heatmap, PlanResponse, RouteResult } from "../api";
import { formatDateTime, formatTime } from "../lib/format";
import { milesAtTime, pointAt, sliceByMiles, type LatLng } from "../lib/geometry";
import { RiskHeatLayer, framesAt } from "../lib/heatLayer";
import { RISK_COLORS, RISK_LABELS } from "../lib/risk";

interface Props {
  plan: PlanResponse | null;
  selectedId: string | null;
  onSelect: (id: string) => void;
  hour: number;
  showHeat: boolean;
  focus: Checkpoint | null;
}

const US_CENTER: LatLng = [38.5, -97];

export function MapView({ plan, selectedId, onSelect, hour, showHeat, focus }: Props) {
  const selected = plan?.routes.find((r) => r.id === selectedId) ?? null;
  return (
    <MapContainer center={US_CENTER} zoom={5} minZoom={3} zoomSnap={0.25} zoomDelta={0.5} className="map" worldCopyJump>
      <TileLayer
        url="https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png"
        subdomains="abcd"
        maxZoom={19}
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>'
      />
      {plan && (
        <>
          <FitToPlan plan={plan} />
          {showHeat && <HeatOverlay heatmap={plan.heatmap} hour={hour} />}
          <OtherRoutes routes={plan.routes} selectedId={selectedId} onSelect={onSelect} />
          {selected && <SelectedRoute route={selected} />}
          {selected && <CheckpointMarkers route={selected} focus={focus} />}
          {selected && <DriverStops route={selected} />}
          <Endpoints plan={plan} />
          <Trucks routes={plan.routes} selectedId={selectedId} hour={hour} onSelect={onSelect} />
        </>
      )}
    </MapContainer>
  );
}

function FitToPlan({ plan }: { plan: PlanResponse }) {
  const map = useMap();
  useEffect(() => {
    const bounds = L.latLngBounds([]);
    for (const r of plan.routes) for (const p of r.geometry) bounds.extend([p[0], p[1]]);
    if (bounds.isValid()) map.fitBounds(bounds, { paddingTopLeft: [40, 40], paddingBottomRight: [40, 130] });
  }, [plan, map]);
  return null;
}

function HeatOverlay({ heatmap, hour }: { heatmap: Heatmap; hour: number }) {
  const map = useMap();
  const layer = useRef<RiskHeatLayer>();

  useEffect(() => {
    if (!map.getPane("heat")) {
      const pane = map.createPane("heat");
      pane.style.zIndex = "350"; // above tiles, below routes and markers
      pane.style.pointerEvents = "none";
    }
    const l = new RiskHeatLayer();
    layer.current = l;
    l.addTo(map);
    return () => {
      l.remove();
      layer.current = undefined;
    };
  }, [map]);

  useEffect(() => {
    layer.current?.setData(heatmap.points, heatmap.cell_deg);
  }, [heatmap]);

  useEffect(() => {
    layer.current?.setValues(framesAt(heatmap.values, hour));
  }, [heatmap, hour]);

  return null;
}

const OtherRoutes = memo(function OtherRoutes({
  routes,
  selectedId,
  onSelect,
}: {
  routes: RouteResult[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  return (
    <>
      {routes
        .filter((r) => r.id !== selectedId)
        .map((r) => (
          <Polyline
            key={r.id}
            positions={r.geometry.map((p) => [p[0], p[1]] as LatLng)}
            pathOptions={{ color: "#4b5568", weight: 5, opacity: 0.55, dashArray: "2 9", lineCap: "round" }}
            eventHandlers={{ click: () => onSelect(r.id) }}
          >
            <Tooltip sticky>
              {r.name}
              {r.recommended ? " (recommended)" : ""}: click to inspect
            </Tooltip>
          </Polyline>
        ))}
    </>
  );
});

const SelectedRoute = memo(function SelectedRoute({ route }: { route: RouteResult }) {
  const all = useMemo(() => route.geometry.map((p) => [p[0], p[1]] as LatLng), [route]);
  const pieces = useMemo(
    () => route.stretches.map((s) => ({ ...s, positions: sliceByMiles(route.geometry, s.start_mi, s.end_mi) })),
    [route],
  );
  return (
    <>
      <Polyline positions={all} pathOptions={{ color: "#ffffff", weight: 10, opacity: 0.95 }} interactive={false} />
      {pieces.map((s, i) => (
        <Polyline
          key={`${route.id}-${i}`}
          positions={s.positions}
          pathOptions={{ color: RISK_COLORS[s.risk], weight: 6, opacity: 1, lineCap: "round" }}
        >
          <Tooltip sticky>
            {route.name}: {RISK_LABELS[s.risk]} from mile {Math.round(s.start_mi)} to {Math.round(s.end_mi)}
          </Tooltip>
        </Polyline>
      ))}
    </>
  );
});

// Memoised so scrubbing the time slider does not touch these markers.
const CheckpointMarkers = memo(function CheckpointMarkers({ route, focus }: { route: RouteResult; focus: Checkpoint | null }) {
  const map = useMap();
  const refs = useRef<Record<number, L.CircleMarker | null>>({});

  useEffect(() => {
    if (!focus) return;
    map.flyTo([focus.lat, focus.lon], Math.max(map.getZoom(), 8), { duration: 0.6 });
    const marker = refs.current[focus.index];
    if (marker) window.setTimeout(() => marker.openPopup(), 650);
  }, [focus, map]);

  return (
    <>
      {route.checkpoints.map((c) => (
        <CircleMarker
          key={`${route.id}-${c.index}`}
          ref={(m) => {
            refs.current[c.index] = m;
          }}
          center={[c.lat, c.lon]}
          radius={c.risk >= 2 ? 6.5 : 5}
          pathOptions={{ color: "#fff", weight: 1.5, fillColor: RISK_COLORS[c.risk], fillOpacity: 1 }}
        >
          <Popup>
            <CheckpointPopup c={c} routeName={route.name} />
          </Popup>
        </CircleMarker>
      ))}
    </>
  );
});

const stopIcons = {
  break: L.divIcon({ className: "stop-icon", html: '<span class="stop">30m</span>', iconSize: [32, 18], iconAnchor: [16, 9] }),
  rest: L.divIcon({ className: "stop-icon", html: '<span class="stop rest">10h</span>', iconSize: [32, 18], iconAnchor: [16, 9] }),
};

const DriverStops = memo(function DriverStops({ route }: { route: RouteResult }) {
  return (
    <>
      {route.stops.map((s) => (
        <Marker key={`${route.id}-${s.kind}-${s.mile}`} position={[s.lat, s.lon]} icon={stopIcons[s.kind]} zIndexOffset={200}>
          <Tooltip direction="top" offset={[0, -10]}>
            {s.label} at mile {Math.round(s.mile)}: {formatTime(s.start)} to {formatTime(s.end)}
          </Tooltip>
        </Marker>
      ))}
    </>
  );
});

function CheckpointPopup({ c, routeName }: { c: Checkpoint; routeName: string }) {
  return (
    <div className="cp-popup">
      <div className="cp-popup-head">
        <strong>
          {routeName} · mile {Math.round(c.mile)}
        </strong>
        <span className="chip" style={{ background: RISK_COLORS[c.risk], color: c.risk === 1 ? "#2b2300" : "#fff" }}>
          {c.risk_label}
        </span>
      </div>
      <div className="cp-popup-eta">Truck here {formatDateTime(c.eta)}</div>
      <table>
        <tbody>
          <tr>
            <th>Wind</th>
            <td>
              {c.wind_mph.toFixed(0)} mph <small>gusts {c.gust_mph.toFixed(0)}</small>
            </td>
            <td>{RISK_LABELS[c.wind_risk]}</td>
          </tr>
          <tr>
            <th>Rain</th>
            <td>{c.rain_in_hr.toFixed(2)} in/hr</td>
            <td>{RISK_LABELS[c.rain_risk]}</td>
          </tr>
          <tr>
            <th>Snow</th>
            <td>{c.snow_in_hr.toFixed(1)} in/hr</td>
            <td>{RISK_LABELS[c.snow_risk]}</td>
          </tr>
        </tbody>
      </table>
      {c.reasons.length > 0 && <div className="cp-popup-why">Driven by: {c.reasons.join(", ")}</div>}
    </div>
  );
}

function endpointIcon(kind: "start" | "end") {
  return L.divIcon({
    className: "endpoint-icon",
    html: `<span class="endpoint ${kind}">${kind === "start" ? "Start" : "End"}</span>`,
    iconSize: [44, 22],
    iconAnchor: [22, 11],
  });
}

const Endpoints = memo(function Endpoints({ plan }: { plan: PlanResponse }) {
  const { origin, destination } = plan.request;
  return (
    <>
      <Marker position={[origin.lat, origin.lon]} icon={endpointIcon("start")} zIndexOffset={2000}>
        <Tooltip direction="top" offset={[0, -12]}>
          Start: {origin.label}
        </Tooltip>
      </Marker>
      <Marker position={[destination.lat, destination.lon]} icon={endpointIcon("end")} zIndexOffset={2000}>
        <Tooltip direction="top" offset={[0, -12]}>
          Destination: {destination.label}
        </Tooltip>
      </Marker>
    </>
  );
});

// Icons are cached so a moving truck keeps the same DOM node (and stays clickable).
const truckIcons = new Map<string, L.DivIcon>();
function truckIcon(id: string, level: number, selected: boolean, arrived: boolean): L.DivIcon {
  const key = `${id}|${level}|${selected}|${arrived}`;
  let icon = truckIcons.get(key);
  if (!icon) {
    icon = L.divIcon({
      className: "truck-icon",
      html: `<span class="truck ${selected ? "sel" : ""} ${arrived ? "arrived" : ""}" style="--c:${RISK_COLORS[level]}">${arrived ? "✓" : id}</span>`,
      iconSize: [28, 28],
      iconAnchor: [14, 14],
    });
    truckIcons.set(key, icon);
  }
  return icon;
}

function riskAtMile(route: RouteResult, mile: number): number {
  for (const s of route.stretches) if (mile >= s.start_mi && mile <= s.end_mi) return s.risk;
  return route.stretches[route.stretches.length - 1]?.risk ?? 0;
}

function resting(route: RouteResult, seconds: number): string | null {
  const t = Date.parse(route.checkpoints[0].eta) + seconds * 1000;
  const stop = route.stops.find((s) => t >= Date.parse(s.start) && t < Date.parse(s.end));
  return stop ? `${stop.label} at mile ${Math.round(stop.mile)}` : null;
}

function Trucks({
  routes,
  selectedId,
  hour,
  onSelect,
}: {
  routes: RouteResult[];
  selectedId: string | null;
  hour: number;
  onSelect: (id: string) => void;
}) {
  const seconds = hour * 3600;
  return (
    <>
      {routes.map((r) => {
        const arrived = seconds >= r.metrics.duration_s;
        const mile = milesAtTime(r.geometry, seconds);
        const pos = pointAt(r.geometry, 2, mile);
        const level = riskAtMile(r, mile);
        const sel = r.id === selectedId;
        const icon = truckIcon(r.id, level, sel, arrived);
        return (
          <Marker
            key={r.id}
            position={pos}
            icon={icon}
            zIndexOffset={sel ? 1000 : 500}
            eventHandlers={{ click: () => onSelect(r.id) }}
          >
            <Tooltip direction="top" offset={[0, -14]}>
              {r.name}: {arrived ? "arrived" : `${resting(r, seconds) ?? `mile ${Math.round(mile)}`}, ${RISK_LABELS[level]}`}
            </Tooltip>
          </Marker>
        );
      })}
    </>
  );
}
