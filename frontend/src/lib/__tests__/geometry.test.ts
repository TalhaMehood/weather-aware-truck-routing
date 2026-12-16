import { describe, expect, it } from "vitest";
import type { GeometryPoint } from "../../api";
import { milesAtTime, pointAt, sliceByMiles } from "../geometry";

// Straight line east along the equator: 10 mi per point, 600 s per point.
const line: GeometryPoint[] = [0, 1, 2, 3].map((i) => [0, i, i * 10, i * 600]);

describe("geometry", () => {
  it("finds the truck position by time", () => {
    expect(milesAtTime(line, 900)).toBeCloseTo(15);
    expect(milesAtTime(line, -5)).toBe(0);
    expect(milesAtTime(line, 99_999)).toBe(30);
  });

  it("interpolates a point by miles", () => {
    expect(pointAt(line, 2, 25)).toEqual([0, 2.5]);
  });

  it("slices a stretch with exact end points", () => {
    const part = sliceByMiles(line, 5, 22);
    expect(part[0]).toEqual([0, 0.5]);
    expect(part[part.length - 1][1]).toBeCloseTo(2.2);
    expect(part).toHaveLength(4); // start, points at 10 and 20 mi, end
  });
});
