import { memo } from "react";
import type { Checkpoint, RouteResult } from "../api";
import { formatTime } from "../lib/format";
import { RISK_COLORS } from "../lib/risk";

interface Props {
  route: RouteResult;
  focusIndex: number | null;
  onFocus: (cp: Checkpoint) => void;
  onlyRisky: boolean;
  onToggleRisky: (v: boolean) => void;
}

export function RiskChip({ level, label }: { level: number; label: string }) {
  return (
    <span className="chip" style={{ background: RISK_COLORS[level], color: level === 1 ? "#2b2300" : "#fff" }}>
      {label}
    </span>
  );
}

export const CheckpointTable = memo(function CheckpointTable({ route, focusIndex, onFocus, onlyRisky, onToggleRisky }: Props) {
  const rows = onlyRisky ? route.checkpoints.filter((c) => c.risk >= 2) : route.checkpoints;
  return (
    <section className="checkpoints">
      <div className="cp-head">
        <h3>
          {route.name} checkpoints <span className="count">{route.checkpoints.length}</span>
        </h3>
        <label className="toggle">
          <input type="checkbox" checked={onlyRisky} onChange={(e) => onToggleRisky(e.target.checked)} />
          High and above only
        </label>
      </div>
      {rows.length === 0 ? (
        <p className="empty">No checkpoint on this route reaches High risk.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Mile</th>
                <th>ETA</th>
                <th title="Sustained wind (gust)">Wind</th>
                <th title="Rain, inches per hour">Rain</th>
                <th title="Snowfall, inches per hour">Snow</th>
                <th>Risk</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr
                  key={c.index}
                  className={c.index === focusIndex ? "focus" : ""}
                  onClick={() => onFocus(c)}
                  title={c.reasons.join(", ") || "No hazard"}
                >
                  <td>{Math.round(c.mile)}</td>
                  <td>{formatTime(c.eta)}</td>
                  <td className={c.wind_risk ? "warn" : ""}>
                    {Math.round(c.wind_mph)}
                    <small> ({Math.round(c.gust_mph)})</small>
                  </td>
                  <td className={c.rain_risk ? "warn" : ""}>{c.rain_in_hr.toFixed(2)}</td>
                  <td className={c.snow_risk ? "warn" : ""}>{c.snow_in_hr.toFixed(1)}</td>
                  <td>
                    <RiskChip level={c.risk} label={c.risk_label} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
});
