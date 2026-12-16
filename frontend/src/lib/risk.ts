export const RISK_LABELS = ["Low", "Moderate", "High", "Severe", "No Travel"] as const;

export const RISK_COLORS = ["#2e9e5b", "#e3b505", "#f07b1d", "#d7263d", "#6c2a8c"] as const;

const RGB: [number, number, number][] = RISK_COLORS.map((hex) => [
  parseInt(hex.slice(1, 3), 16),
  parseInt(hex.slice(3, 5), 16),
  parseInt(hex.slice(5, 7), 16),
]);

/**
 * Colour for a continuous risk score (0..4, where Math.floor(score) is the level).
 * Each level's own colour sits in the middle of its band, so a value keeps its
 * level's colour and only blends near the band edges. This keeps the heatmap
 * smooth without making a Low area look Moderate.
 */
export function scoreToRgb(score: number): [number, number, number] {
  const s = Math.min(Math.max(score, 0), 4);
  const pos = s - 0.5; // band centres at 0.5, 1.5, 2.5, 3.5
  if (pos <= 0) return RGB[0];
  if (pos >= 3.5) return RGB[4];
  const i = Math.floor(pos);
  const f = pos - i;
  const a = RGB[i];
  const b = RGB[Math.min(i + 1, 4)];
  return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f];
}

export const RISK_HINTS = [
  "Wind < 25 mph, rain < 0.10 in/hr, snow < 0.5 in/hr",
  "Wind 25-34 mph, rain 0.10-0.25, snow 0.5-1.0",
  "Wind 35-44 mph, rain 0.25-0.50, snow 1.0-2.0",
  "Wind 45-54 mph, rain 0.50-1.00, snow 2.0-3.0; or 35-44 mph with over 40,000 lb",
  "Wind 55+ mph, rain over 1.00, snow over 3.0; or 45-54 mph with over 30,000 lb",
];
