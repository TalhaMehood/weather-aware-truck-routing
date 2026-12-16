import { useEffect, useId, useRef, useState } from "react";
import { geocode, type Place } from "../api";

interface Props {
  label: string;
  value: Place | null;
  text: string;
  onText: (text: string) => void;
  onSelect: (place: Place) => void;
  placeholder?: string;
}

/** Text box with place suggestions. Typing clears the chosen place until one is picked. */
export function PlaceInput({ label, value, text, onText, onSelect, placeholder }: Props) {
  const [results, setResults] = useState<Place[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [loading, setLoading] = useState(false);
  const id = useId();
  const blurTimer = useRef<number>();

  useEffect(() => {
    const q = text.trim();
    if (q.length < 2 || (value && value.label === text)) {
      setResults([]);
      return;
    }
    const ctrl = new AbortController();
    const t = window.setTimeout(async () => {
      setLoading(true);
      try {
        const res = await geocode(q, ctrl.signal);
        setResults(res.results);
        setActive(res.results.length ? 0 : -1);
      } catch {
        if (!ctrl.signal.aborted) setResults([]);
      } finally {
        if (!ctrl.signal.aborted) setLoading(false);
      }
    }, 280);
    return () => {
      ctrl.abort();
      window.clearTimeout(t);
    };
  }, [text, value]);

  function choose(place: Place) {
    onSelect(place);
    setOpen(false);
    setResults([]);
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (!open || !results.length) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((a) => (a + 1) % results.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => (a - 1 + results.length) % results.length);
    } else if (e.key === "Enter" && active >= 0) {
      e.preventDefault();
      choose(results[active]);
    } else if (e.key === "Escape") {
      setOpen(false);
    }
  }

  const listId = `${id}-list`;
  const showList = open && results.length > 0;

  return (
    <div className="field place-field">
      <label htmlFor={id}>{label}</label>
      <div className="place-box">
        <input
          id={id}
          value={text}
          placeholder={placeholder}
          autoComplete="off"
          role="combobox"
          aria-expanded={showList}
          aria-controls={listId}
          aria-autocomplete="list"
          onChange={(e) => {
            onText(e.target.value);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => {
            blurTimer.current = window.setTimeout(() => setOpen(false), 150);
          }}
          onKeyDown={onKeyDown}
        />
        {value && value.label === text ? <span className="place-ok" title="Place found">✓</span> : null}
        {loading ? <span className="place-spin" aria-hidden /> : null}
      </div>
      {showList && (
        <ul className="suggestions" id={listId} role="listbox">
          {results.map((p, i) => (
            <li
              key={`${p.label}-${i}`}
              role="option"
              aria-selected={i === active}
              className={i === active ? "active" : ""}
              onMouseDown={(e) => {
                e.preventDefault();
                window.clearTimeout(blurTimer.current);
                choose(p);
              }}
              onMouseEnter={() => setActive(i)}
            >
              {p.label}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
