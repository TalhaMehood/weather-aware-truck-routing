// Types mirror backend/routing/services/planner.py.

export interface Place {
  label: string;
  lat: number;
  lon: number;
}

export interface Checkpoint {
  index: number;
  mile: number;
  lat: number;
  lon: number;
  eta: string;
  offset_s: number;
  wind_mph: number;
  gust_mph: number;
  rain_in_hr: number;
  snow_in_hr: number;
  risk: number;
  risk_label: string;
  wind_risk: number;
  rain_risk: number;
  snow_risk: number;
  score: number;
  reasons: string[];
}

export interface Stretch {
  start_mi: number;
  end_mi: number;
  risk: number;
}

export interface RouteMetrics {
  distance_mi: number;
  /** door to door, including driver breaks and rests */
  duration_s: number;
  driving_s: number;
  stops_s: number;
  arrival: string;
  low_mi: number;
  moderate_mi: number;
  high_mi: number;
  severe_mi: number;
  no_travel_mi: number;
  avg_risk: number;
  max_risk: number;
  max_risk_label: string;
}

export interface DriverStop {
  kind: "break" | "rest";
  label: string;
  mile: number;
  lat: number;
  lon: number;
  start: string;
  end: string;
}

/** [lat, lon, mile from start, seconds from departure] */
export type GeometryPoint = [number, number, number, number];

export interface RouteResult {
  id: string;
  name: string;
  roads: string;
  source: string;
  metrics: RouteMetrics;
  geometry: GeometryPoint[];
  checkpoints: Checkpoint[];
  stretches: Stretch[];
  stops: DriverStop[];
  recommended: boolean;
  rank: number;
}

export interface Heatmap {
  start: string;
  hours: number;
  cell_deg: number;
  corridor_mi: number;
  points: [number, number][];
  /** values[hour][point] = continuous risk score 0..4 */
  values: number[][];
}

export interface PlanResponse {
  request: {
    origin: Place;
    destination: Place;
    departure: string;
    load_lb: number;
    interval_mi: number;
    hos: boolean;
  };
  routes: RouteResult[];
  recommendation: {
    route_id: string;
    order: string[];
    rule: string;
    reasons: string[];
    warning: string | null;
  };
  heatmap: Heatmap;
  meta: {
    weather_source: string;
    routing_source: string;
    truck_max_speed_mph: number;
    weather_points: number;
    hos: boolean;
    notes: string[];
    generated_at: string;
  };
}

export interface PlanInput {
  origin: Place;
  destination: Place;
  departure: string;
  load_lb: number;
  interval_mi: number;
  hos: boolean;
}

export class ApiError extends Error {
  fields?: Record<string, unknown>;
  constructor(message: string, fields?: Record<string, unknown>) {
    super(message);
    this.fields = fields;
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch {
    throw new ApiError("Cannot reach the server. Check your connection and try again.");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const fields = data?.fields as Record<string, unknown> | undefined;
    const detail = fields ? flattenFieldErrors(fields) : "";
    throw new ApiError(detail || data?.error || `Request failed (${res.status}).`, fields);
  }
  return data as T;
}

function flattenFieldErrors(fields: Record<string, unknown>, prefix = ""): string {
  const parts: string[] = [];
  for (const [key, value] of Object.entries(fields)) {
    const name = key === "non_field_errors" ? "" : `${prefix}${key.replace("_", " ")}: `;
    if (Array.isArray(value)) parts.push(name + value.join(" "));
    else if (value && typeof value === "object") parts.push(flattenFieldErrors(value as Record<string, unknown>, `${key} `));
  }
  return parts.join(" ");
}

export function geocode(q: string, signal?: AbortSignal): Promise<{ results: Place[] }> {
  return request(`/api/geocode?q=${encodeURIComponent(q)}`, { signal });
}

export function planTrip(input: PlanInput): Promise<PlanResponse> {
  return request("/api/plan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}
