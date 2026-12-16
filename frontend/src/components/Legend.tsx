import { RISK_COLORS, RISK_HINTS, RISK_LABELS } from "../lib/risk";

export function Legend({ loadLb }: { loadLb: number | null }) {
  return (
    <div className="legend" aria-label="Risk legend">
      <div className="legend-title">Weather risk{loadLb != null ? ` · ${loadLb.toLocaleString()} lb` : ""}</div>
      {RISK_LABELS.map((label, i) => (
        <div key={label} className="legend-row" title={RISK_HINTS[i]}>
          <span className="swatch" style={{ background: RISK_COLORS[i] }} />
          {label}
        </div>
      ))}
      <div className="legend-note">
        Route colours: risk when the truck reaches each stretch. Heatmap: risk at the slider time.
      </div>
    </div>
  );
}
