import { useState } from "react";
import type { Place } from "../api";
import { nextHourLocalInput } from "../lib/format";
import { PlaceInput } from "./PlaceInput";

export interface TripFormValues {
  origin: Place | null;
  originText: string;
  destination: Place | null;
  destinationText: string;
  departure: string; // datetime-local value
  loadLb: number;
  intervalMi: 10 | 25 | 50;
  hos: boolean;
}

export const EXAMPLE: Pick<TripFormValues, "origin" | "originText" | "destination" | "destinationText"> = {
  origin: { label: "Dallas, Texas, USA", lat: 32.7767, lon: -96.797 },
  originText: "Dallas, Texas, USA",
  destination: { label: "Denver, Colorado, USA", lat: 39.7392, lon: -104.9903 },
  destinationText: "Denver, Colorado, USA",
};

export function initialForm(): TripFormValues {
  return { ...EXAMPLE, departure: nextHourLocalInput(), loadLb: 38000, intervalMi: 25, hos: true };
}

interface Props {
  values: TripFormValues;
  onChange: (values: TripFormValues) => void;
  onSubmit: () => void;
  loading: boolean;
}

const INTERVALS = [10, 25, 50] as const;

export function TripForm({ values, onChange, onSubmit, loading }: Props) {
  const [loadText, setLoadText] = useState(String(values.loadLb));
  const set = (patch: Partial<TripFormValues>) => onChange({ ...values, ...patch });
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;

  return (
    <form
      className="trip-form"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
    >
      <div className="od">
        <PlaceInput
          label="Origin"
          value={values.origin}
          text={values.originText}
          placeholder="City, address or lat, lon"
          onText={(t) => set({ originText: t, origin: values.origin?.label === t ? values.origin : null })}
          onSelect={(p) => set({ origin: p, originText: p.label })}
        />
        <button
          type="button"
          className="swap"
          title="Swap origin and destination"
          aria-label="Swap origin and destination"
          onClick={() =>
            set({
              origin: values.destination,
              originText: values.destinationText,
              destination: values.origin,
              destinationText: values.originText,
            })
          }
        >
          ⇅
        </button>
        <PlaceInput
          label="Destination"
          value={values.destination}
          text={values.destinationText}
          placeholder="City, address or lat, lon"
          onText={(t) => set({ destinationText: t, destination: values.destination?.label === t ? values.destination : null })}
          onSelect={(p) => set({ destination: p, destinationText: p.label })}
        />
      </div>

      <div className="row2">
        <div className="field">
          <label htmlFor="departure">Departure</label>
          <input
            id="departure"
            type="datetime-local"
            value={values.departure}
            onChange={(e) => set({ departure: e.target.value })}
            required
          />
          <small className="hint">{tz}</small>
        </div>
        <div className="field">
          <label htmlFor="load">Load weight</label>
          <div className="suffix">
            <input
              id="load"
              type="number"
              inputMode="numeric"
              min={0}
              max={80000}
              step={500}
              value={loadText}
              onChange={(e) => {
                setLoadText(e.target.value);
                const n = Number(e.target.value);
                if (Number.isFinite(n)) set({ loadLb: n });
              }}
              required
            />
            <span>lb</span>
          </div>
          <small className="hint">Above 30,000 / 40,000 lb raises wind risk</small>
        </div>
      </div>

      <div className="field">
        <span className="label" id="interval-label">
          Weather checkpoint every
        </span>
        <div className="segmented" role="radiogroup" aria-labelledby="interval-label">
          {INTERVALS.map((mi) => (
            <button
              key={mi}
              type="button"
              role="radio"
              aria-checked={values.intervalMi === mi}
              className={values.intervalMi === mi ? "on" : ""}
              onClick={() => set({ intervalMi: mi })}
            >
              {mi} mi
            </button>
          ))}
        </div>
      </div>

      <label className="toggle hos-toggle" title="FMCSA: 30 min break after 8 h of driving, 10 h off duty after 11 h">
        <input type="checkbox" checked={values.hos} onChange={(e) => set({ hos: e.target.checked })} />
        Include driver breaks in ETAs (30 min after 8 h, 10 h rest after 11 h)
      </label>

      <button className="primary" type="submit" disabled={loading}>
        {loading ? "Checking routes and forecasts…" : "Plan routes"}
      </button>
    </form>
  );
}
