import type { PlanResponse, RouteResult } from "../api";
import { formatDuration, formatMiles, formatTime } from "../lib/format";
import { RISK_COLORS, RISK_LABELS } from "../lib/risk";

interface Props {
  plan: PlanResponse;
  selectedId: string;
  onSelect: (id: string) => void;
}

export function Recommendation({ plan }: { plan: PlanResponse }) {
  const rec = plan.recommendation;
  const best = plan.routes.find((r) => r.id === rec.route_id)!;
  return (
    <section className={`recommendation ${rec.warning ? (best.metrics.no_travel_mi > 0 ? "danger" : "caution") : ""}`}>
      <div className="rec-head">
        <span className="rec-kicker">Recommended</span>
        <strong>{best.name}</strong>
        <span className="rec-sub">
          {formatMiles(best.metrics.distance_mi)} · {formatDuration(best.metrics.duration_s)}
        </span>
      </div>
      {rec.warning && <p className="rec-warning">{rec.warning}</p>}
      <ul className="rec-reasons">
        {rec.reasons.map((r) => (
          <li key={r}>{r}</li>
        ))}
      </ul>
      <p className="rec-rule">Ranking: {rec.rule}</p>
    </section>
  );
}

export function RouteCards({ plan, selectedId, onSelect }: Props) {
  const ordered = [...plan.routes].sort((a, b) => a.rank - b.rank);
  return (
    <section className="route-cards" aria-label="Route options">
      {ordered.map((r) => (
        <RouteCard key={r.id} route={r} selected={r.id === selectedId} onSelect={() => onSelect(r.id)} />
      ))}
    </section>
  );
}

function RouteCard({ route, selected, onSelect }: { route: RouteResult; selected: boolean; onSelect: () => void }) {
  const m = route.metrics;
  const miles = [m.low_mi, m.moderate_mi, m.high_mi, m.severe_mi, m.no_travel_mi];
  const total = miles.reduce((a, b) => a + b, 0) || 1;
  return (
    <button type="button" className={`route-card ${selected ? "selected" : ""}`} onClick={onSelect} aria-pressed={selected}>
      <div className="rc-top">
        <span className="rc-name">{route.name}</span>
        {route.recommended ? <span className="badge rec">Recommended</span> : <span className="badge">#{route.rank}</span>}
        {route.source === "via point" && (
          <span className="badge muted" title="Built by routing through a via point because the router returned fewer than three alternatives">
            via point
          </span>
        )}
      </div>
      {route.roads && <div className="rc-roads">{route.roads}</div>}
      <div className="rc-stats">
        <span>{formatMiles(m.distance_mi)}</span>
        <span title={m.stops_s ? `${formatDuration(m.driving_s)} driving + ${formatDuration(m.stops_s)} of breaks` : "Driving time"}>
          {formatDuration(m.duration_s)}
        </span>
        <span title={new Date(m.arrival).toString()}>arrives {formatTime(m.arrival)}</span>
      </div>
      {m.stops_s > 0 && (
        <div className="rc-hos">
          {formatDuration(m.driving_s)} driving + {route.stops.map((s) => s.label).join(", ")}
        </div>
      )}
      <div className="risk-bar" aria-label="Miles by risk level">
        {miles.map((mi, level) =>
          mi > 0 ? (
            <span
              key={level}
              style={{ width: `${(mi / total) * 100}%`, background: RISK_COLORS[level] }}
              title={`${RISK_LABELS[level]}: ${Math.round(mi)} mi`}
            />
          ) : null,
        )}
      </div>
      <div className="rc-risk">
        <Metric label="No Travel" value={m.no_travel_mi} level={4} />
        <Metric label="Severe" value={m.severe_mi} level={3} />
        <Metric label="High" value={m.high_mi} level={2} />
        <span className="avg" title="Distance-weighted average of the risk level (0 Low to 4 No Travel)">
          avg {m.avg_risk.toFixed(2)}
        </span>
      </div>
    </button>
  );
}

function Metric({ label, value, level }: { label: string; value: number; level: number }) {
  return (
    <span className={`metric ${value > 0 ? "hot" : ""}`} style={value > 0 ? { color: RISK_COLORS[level] } : undefined}>
      <b>{Math.round(value)}</b> mi {label}
    </span>
  );
}
