import { useEffect, useRef } from "react";
import { formatDateTime } from "../lib/format";

interface Props {
  departure: string;
  hours: number;
  hour: number;
  onHour: (h: number) => void;
  playing: boolean;
  onPlaying: (p: boolean) => void;
  showHeat: boolean;
  onShowHeat: (v: boolean) => void;
  status: string;
}

const HOURS_PER_SECOND = 4;

export function TimeSlider({ departure, hours, hour, onHour, playing, onPlaying, showHeat, onShowHeat, status }: Props) {
  const hourRef = useRef(hour);
  hourRef.current = hour;

  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    let last = performance.now();
    const tick = (now: number) => {
      const next = hourRef.current + ((now - last) / 1000) * HOURS_PER_SECOND;
      last = now;
      if (next >= hours) {
        onHour(hours);
        onPlaying(false);
        return;
      }
      onHour(next);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, hours, onHour, onPlaying]);

  const at = new Date(new Date(departure).getTime() + hour * 3600_000);
  const totalMinutes = Math.round(hour * 60);
  const whole = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;

  return (
    <div className="time-slider" role="group" aria-label="Forecast time">
      <button
        type="button"
        className="play"
        onClick={() => {
          if (!playing && hour >= hours) onHour(0);
          onPlaying(!playing);
        }}
        aria-label={playing ? "Pause" : "Play"}
        title={playing ? "Pause" : "Play the next 48 hours"}
      >
        {playing ? "❚❚" : "▶"}
      </button>
      <div className="ts-main">
        <div className="ts-labels">
          <strong>
            +{whole} h{minutes ? ` ${String(minutes).padStart(2, "0")} m` : ""}
          </strong>
          <span>{formatDateTime(at)}</span>
          <span className="ts-status">{status}</span>
        </div>
        <input
          type="range"
          min={0}
          max={hours}
          step={0.25}
          value={hour}
          onChange={(e) => {
            onPlaying(false);
            onHour(Number(e.target.value));
          }}
          aria-label="Hours after departure"
          list="ts-ticks"
        />
        <datalist id="ts-ticks">
          {Array.from({ length: hours / 6 + 1 }, (_, i) => (
            <option key={i} value={i * 6} />
          ))}
        </datalist>
        <div className="ts-ticks" aria-hidden>
          {Array.from({ length: hours / 6 + 1 }, (_, i) => (
            <span key={i}>{i * 6}h</span>
          ))}
        </div>
      </div>
      <label className="toggle heat-toggle">
        <input type="checkbox" checked={showHeat} onChange={(e) => onShowHeat(e.target.checked)} />
        Heatmap
      </label>
    </div>
  );
}
