import { describe, expect, it } from "vitest";
import { cursorText, defaultStyle, formatLonLat, lonlatAt, restoreStyle, type GeoContext } from "./geoContext";

const table = { x0: 0, x1: 10, y0: 0, y1: 10, n: 2, lon: [-100, -99, -100, -99], lat: [35, 35, 36, 36] };
const geo: GeoContext = {
  supported: true, lonlat: table,
  layers: [{ kind: "states", label: "States", available: true, shown: true },
    { kind: "counties", label: "Counties", available: true, shown: false },
    { kind: "roads", label: "Roads", available: false, reason: "No offline road source" }],
};

describe("geography", () => {
  it("reads lat/lon bilinearly and only inside the table", () => {
    const [lon, lat] = lonlatAt(table, 5, 5)!;
    expect(lon).toBeCloseTo(-99.5); expect(lat).toBeCloseTo(35.5);
    expect(lonlatAt(table, -1, 5)).toBeNull();
    expect(formatLonLat([-97.25, 35.5])).toBe("35.500° N, 97.250° W");
  });
  it("explains a grid without a map projection", () => {
    expect(cursorText({ supported: false, layers: [] }, 1, 1)).toMatch(/model grid/);
    expect(cursorText(geo, 20, 20)).toBe("");
  });
  it("starts from the shown layers and drops unavailable ones on restore", () => {
    expect(defaultStyle(geo).shown).toEqual(["states"]);
    const s = restoreStyle(geo, { shown: ["counties", "roads", "lakes"], graticule: true, color: "#ff0000", width: 9 });
    expect(s.shown).toEqual(["counties"]);
    expect(s.color).toBe("#ff0000"); expect(s.width).toBe(1);
    expect(restoreStyle({ supported: false, layers: [] }, { graticule: true }).graticule).toBe(false);
  });
});
