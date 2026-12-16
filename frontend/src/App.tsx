import { useCallback, useMemo, useState } from "react";
import { ApiError, geocode, planTrip, type Checkpoint, type Place, type PlanResponse } from "./api";
import { CheckpointTable } from "./components/CheckpointTable";
import { Legend } from "./components/Legend";
import { MapView } from "./components/MapView";
import { Recommendation, RouteCards } from "./components/RouteCards";
import { TimeSlider } from "./components/TimeSlider";
import { TripForm, initialForm, type TripFormValues } from "./components/TripForm";
import { localInputToIso } from "./lib/format";
import { milesAtTime } from "./lib/geometry";
import { RISK_LABELS } from "./lib/risk";

async function resolvePlace(place: Place | null, text: string, label: string): Promise<Place> {
  if (place && place.label === text) return place;
  if (!text.trim()) throw new ApiError(`Enter the ${label.toLowerCase()}.`);
  const { results } = await geocode(text.trim());
  if (!results.length) throw new ApiError(`Could not find "${text}". Try a city name or "lat, lon".`);
  return results[0];
}

export default function App() {
  const [form, setForm] = useState<TripFormValues>(initialForm);
  const [plan, setPlan] = useState<PlanResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [hour, setHour] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [showHeat, setShowHeat] = useState(true);
  const [focus, setFocus] = useState<Checkpoint | null>(null);
  const [onlyRisky, setOnlyRisky] = useState(false);

  const submit = useCallback(async () => {
    setLoading(true);
    setError(null);
    setPlaying(false);
    try {
      const origin = await resolvePlace(form.origin, form.originText, "Origin");
      const destination = await resolvePlace(form.destination, form.destinationText, "Destination");
      setForm((f) => ({ ...f, origin, originText: origin.label, destination, destinationText: destination.label }));
      const result = await planTrip({
        origin,
        destination,
        departure: localInputToIso(form.departure),
        load_lb: form.loadLb,
        interval_mi: form.intervalMi,
        hos: form.hos,
      });
      setPlan(result);
      setSelectedId(result.recommendation.route_id);
      setHour(0);
      setFocus(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setLoading(false);
    }
  }, [form]);

  const selected = plan?.routes.find((r) => r.id === selectedId) ?? null;

  const status = useMemo(() => {
    if (!selected) return "";
    const seconds = hour * 3600;
    if (seconds >= selected.metrics.duration_s) return `${selected.name} truck has arrived`;
    const t = Date.parse(plan!.request.departure) + seconds * 1000;
    const stop = selected.stops.find((s) => t >= Date.parse(s.start) && t < Date.parse(s.end));
    if (stop) return `${selected.name} driver on ${stop.label} at mile ${Math.round(stop.mile)}`;
    const mile = milesAtTime(selected.geometry, seconds);
    const stretch = selected.stretches.find((s) => mile >= s.start_mi && mile <= s.end_mi);
    return `${selected.name} truck at mile ${Math.round(mile)} of ${Math.round(selected.metrics.distance_mi)}${
      stretch ? ` · ${RISK_LABELS[stretch.risk]}` : ""
    }`;
  }, [selected, hour, plan]);

  const selectRoute = useCallback((id: string) => {
    setSelectedId(id);
    setFocus(null);
  }, []);

  const maxHour = plan?.heatmap.hours ?? 48;
  const focusCheckpoint = useCallback(
    (c: Checkpoint) => {
      setFocus(c);
      setPlaying(false);
      // Jump the slider to when the truck is there, so the heatmap shows the same moment.
      setHour(Math.min(Math.round((c.offset_s / 3600) * 4) / 4, maxHour));
    },
    [maxHour],
  );

  return (
    <div className="app">
      <aside className="sidebar">
        <header className="brand">
          <div className="logo" aria-hidden>
            <svg viewBox="0 0 32 32" width="30" height="30">
              <rect width="32" height="32" rx="7" fill="#1f2a44" />
              <path d="M6 20h13V11H6z" fill="#f07b1d" />
              <path d="M19 14h4l3 3v3h-7z" fill="#e3b505" />
              <circle cx="10" cy="22" r="2.4" fill="#fff" />
              <circle cx="22" cy="22" r="2.4" fill="#fff" />
            </svg>
          </div>
          <div>
            <h1>Weather Aware Truck Routing</h1>
            <p>Three routes, forecast at the truck's ETA, ranked by risk.</p>
          </div>
        </header>

        <TripForm values={form} onChange={setForm} onSubmit={submit} loading={loading} />

        {error && (
          <div className="error" role="alert">
            {error}
          </div>
        )}

        {plan ? (
          <div className="results">
            {plan.meta.weather_source === "demo" && (
              <div className="demo-banner">Demo weather: a made-up storm for offline testing, not a real forecast.</div>
            )}
            <Recommendation plan={plan} />
            <RouteCards plan={plan} selectedId={selectedId ?? ""} onSelect={selectRoute} />
            {selected && (
              <CheckpointTable
                route={selected}
                focusIndex={focus?.index ?? null}
                onlyRisky={onlyRisky}
                onToggleRisky={setOnlyRisky}
                onFocus={focusCheckpoint}
              />
            )}
            <footer className="meta">
              Forecast: {plan.meta.weather_source === "demo" ? "demo data" : "Open-Meteo"} · Routing:{" "}
              {plan.meta.routing_source === "fixture" ? "offline sample routes" : "OSRM"} · Truck speed capped at{" "}
              {plan.meta.truck_max_speed_mph} mph · {plan.meta.hos ? "driver breaks included" : "no driver breaks"} ·{" "}
              {plan.meta.weather_points} forecast locations
              {plan.meta.notes.map((n) => (
                <div key={n}>{n}</div>
              ))}
            </footer>
          </div>
        ) : (
          !loading && (
            <div className="intro">
              <p>
                Pick a trip and press <b>Plan routes</b>. Each route gets a weather checkpoint at the chosen interval, read at
                the hour the truck will actually be there, and scored with the wind, rain, snow and load rules.
              </p>
              <p>The Dallas to Denver example is filled in to start.</p>
            </div>
          )
        )}
      </aside>

      <main className="map-area">
        <MapView plan={plan} selectedId={selectedId} onSelect={selectRoute} hour={hour} showHeat={showHeat} focus={focus} />
        <Legend loadLb={plan ? plan.request.load_lb : null} />
        {plan && (
          <TimeSlider
            departure={plan.request.departure}
            hours={plan.heatmap.hours}
            hour={hour}
            onHour={setHour}
            playing={playing}
            onPlaying={setPlaying}
            showHeat={showHeat}
            onShowHeat={setShowHeat}
            status={status}
          />
        )}
        {loading && (
          <div className="map-loading">
            <span className="spinner" /> Fetching routes and forecasts…
          </div>
        )}
      </main>
    </div>
  );
}
