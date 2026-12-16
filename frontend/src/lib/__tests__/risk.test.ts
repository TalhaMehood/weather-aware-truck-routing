import { describe, expect, it } from "vitest";
import { RISK_COLORS, scoreToRgb } from "../risk";

const hex = (rgb: number[]) => "#" + rgb.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");

describe("scoreToRgb", () => {
  it("uses each level's own colour in the middle of its band", () => {
    expect(hex(scoreToRgb(0))).toBe(RISK_COLORS[0]);
    expect(hex(scoreToRgb(1.5))).toBe(RISK_COLORS[1]);
    expect(hex(scoreToRgb(3.5))).toBe(RISK_COLORS[3]);
    expect(hex(scoreToRgb(4))).toBe(RISK_COLORS[4]);
  });

  it("blends between neighbouring levels at a band edge", () => {
    const edge = hex(scoreToRgb(2));
    expect(edge).not.toBe(RISK_COLORS[1]);
    expect(edge).not.toBe(RISK_COLORS[2]);
  });
});
