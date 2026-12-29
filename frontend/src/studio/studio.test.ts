import { describe, expect, it } from "vitest";
import { colorMatrix, typedValue, VISION, boxOf, cellsOf, corner, covered, joined, letterOf, regrid, separated, decodePicture, dividers, dropCell, framesOf, freeCells, hit, LAYOUTS, linePath, middles, ownerOf, placeOf, rangeOf, reshaped, resized, selectedAt, side, sidesOf, simplified, type Box, type Figure, type Picture, type Point } from "./studio";

// Two maps over a full-width series, with an inset in the first map.
const panel = (id: number, cell: [number, number, number, number]) =>
  ({ id, letter: "abc"[id], kind: "Plan view", type: "plan", title: "", cell, insets: id ? [] : [1], layers: [] });
const figure: Figure = { rev: 3, kinds: [], grid: { widths: [1, 1], heights: [2, 1] },
  panels: [panel(0, [0, 0, 1, 1]), panel(1, [0, 1, 1, 1]), panel(2, [1, 0, 1, 2])] };
const a: Box = [0.1, 0.45, 0.1, 0.6], b: Box = [0.55, 0.9, 0.1, 0.6], c: Box = [0.1, 0.9, 0.7, 0.95];
const picture: Picture = { url: "", rev: 3, frame: null, size: [800, 600], inches: [8, 6], secs: { read: 0, draw: 0 }, missing: [], code_error: "", undrawn: [],
  boxes: [[-1, [0.3, 0.44, 0.12, 0.3]], [0, a], [1, b], [2, c]], marks: [], limits: [],
  parts: [{ box: [0.1, 0.9, 0.61, 0.64], panel: 0, part: "colorbar", panels: [0, 1] }],
  cells: [[0, 0, a], [0, 1, b], [1, 0, c]] };

it("finds what a press is on: parts, then insets, then panels, then the figure", () => {
  expect(hit(picture, [0.5, 0.62])).toEqual({ panel: null, part: "colorbar", bar: 0 });
  expect(hit(picture, [0.4, 0.2])).toEqual({ panel: -1 });
  expect(hit(picture, [0.2, 0.5])).toEqual({ panel: 0 });
  expect(hit(picture, [0.01, 0.01])).toEqual({ panel: null });
});

it("shows the settings of what is selected, and outlines what they are of", () => {
  expect(placeOf(figure, hit(picture, [0.5, 0.62]), "look").node).toBe("bar:0");
  expect(placeOf(figure, { panel: 1, part: "xlabel" }, "layers")).toEqual({ node: "panel:1", part: "xlabel", tool: "layers" });
  expect(placeOf(figure, { panel: -1 }).node).toBe("inset:0:1");
  for (const node of ["panel:1", "inset:0:1", "bar:0", "figure"]) expect(placeOf(figure, selectedAt(node)!).node).toBe(node);
  expect(selectedAt("kind:plan")).toBeUndefined();
});

it("types over the ends of axes and colorbars, whichever way they run", () => {
  const end = { box: a, panel: 0, axis: "y", end: 0, values: [1050, 100], note: "", drawn: true } as const; // (pressure: its bottom is the maximum)
  expect(rangeOf({ ...end, values: [1050, 100] })).toEqual({ bounds: [100, 1050], at: 1 });
  expect(rangeOf({ ...end, values: [-12.5, 12.500000001], end: 1 })).toEqual({ bounds: [-12.5, 12.5], at: 1 });
  expect(ownerOf(picture, { ...end, values: [0, 1] })).toEqual({ panel: 0 });
  expect(ownerOf(picture, { ...end, values: [0, 1], axis: "bar" })).toEqual({ panel: null, part: "colorbar", bar: 0 });
  expect(ownerOf(picture, { ...end, values: [0, 1], axis: "bar", panel: 2 })).toEqual({ panel: 2, part: "own colorbar" });
});

it("puts dividers only where panels on both sides meet", () => {
  const [column, row, ...rest] = dividers(figure, picture);
  expect(rest).toEqual([]);
  expect(column).toMatchObject({ key: "widths", index: 0, dir: "row", size: 50 });
  expect(column.at).toBeCloseTo(50);
  expect([column.from, column.to]).toEqual([10, 60]); // (not through the full-width series)
  expect(row).toMatchObject({ key: "heights", dir: "column" });
  expect(row.at).toBeCloseTo(65);
  expect(resized([1, 1, 2], 1, 50)).toEqual([1, 1.5, 1.5]);
});

it("swaps panels of one shape only", () => {
  expect(dropCell(figure, picture, figure.panels[0], [0.6, 0.3])).toMatchObject({ row: 0, col: 1, other: 1, ok: true });
  expect(dropCell(figure, picture, figure.panels[0], [0.5, 0.8])).toMatchObject({ other: 2, ok: false });
  expect(dropCell(figure, picture, figure.panels[0], [0.2, 0.3])).toBeUndefined();
});

it("snaps legends to corners and colorbars to sides", () => {
  expect(corner(a, [0.12, 0.5]).location).toBe("lower left");
  expect(side([0, 1, 0, 1], [0.5, 0.9]).location).toBe("bottom");
  expect(side([0, 1, 0, 1], [0.95, 0.5]).location).toBe("right");
});

it("reads a preview's places and picture", async () => {
  const head = new TextEncoder().encode(JSON.stringify({ rev: 7, boxes: [] })), png = [1, 2, 3];
  const bytes = new Uint8Array(4 + head.length + png.length);
  new DataView(bytes.buffer).setUint32(0, head.length, true);
  bytes.set(head, 4); bytes.set(png, 4 + head.length);
  const got = await decodePicture(new Response(bytes));
  expect(got.rev).toBe(7);
  expect((await (await fetch(got.url)).arrayBuffer()).byteLength).toBe(3);
});

it("lays out new figures without gaps or overlaps", () => {
  expect(cellsOf(["AB", "CC"])).toEqual([[0, 0, 1, 1], [0, 1, 1, 1], [1, 0, 1, 2]]);
  for (const l of LAYOUTS) {
    const cells = cellsOf(l.rows);
    expect(cells.length).toBe(l.kinds.length);
    expect(cells.reduce((n, c) => n + c[2] * c[3], 0)).toBe(l.rows.length * l.rows[0].length);
    if (l.heights) expect(l.heights.length).toBe(l.rows.length);
  }
});

it("builds a grid of any size, its cells joined and separated", () => {
  const three = regrid([], 3, 3);
  expect(three.map(p => p.cell.join())).toEqual(["0,0,1,1", "0,1,1,1", "0,2,1,1", "1,0,1,1", "1,1,1,1", "1,2,1,1", "2,0,1,1", "2,1,1,1", "2,2,1,1"]);
  const wide = joined(three, covered(three, [2, 0, 1, 1], [2, 2, 1, 1]));
  expect(wide).toHaveLength(7);
  expect(wide[6].cell).toEqual([2, 0, 1, 3]);
  expect(covered(wide, [1, 1, 1, 1], [2, 1, 1, 1])).toHaveLength(4); // (the wide one whole, so the row above it too)
  expect(separated(wide, [wide[6]])).toEqual(three);
  expect(regrid(wide, 3, 2).at(-1)!.cell).toEqual([2, 0, 1, 2]); // (cut to the smaller grid)
  expect(regrid(wide, 4, 4)).toHaveLength(7 + 7);
  expect([0, 25, 26, 143].map(letterOf)).toEqual(["a", "z", "aa", "en"]);
});

it("knows the empty cells, what is beside a panel, and the box a drag draws in it", () => {
  const less = { ...figure, panels: figure.panels.slice(0, 1) };
  expect(freeCells(less, picture).map(([r, c]) => [r, c])).toEqual([[0, 1], [1, 0]]);
  expect(freeCells(figure, picture)).toEqual([]);
  expect(sidesOf(figure, figure.panels[1])).toEqual(["left", "below"]);
  expect(boxOf(a, [0.3, 0.5], [0.9, 0.2])).toEqual([0.3, 0.45, 0.2, 0.5]);
});

it("counts an animation's frames", () => {
  const times = [0, 600, 1200, 1800].map(t => [`${t / 60} min`, t] as [string, number]);
  expect(framesOf(times, 1)).toHaveLength(4);
  expect(framesOf(times, 2).map(f => f[1])).toEqual([0, 1200]);
  expect(framesOf(times, 1, 1200)).toHaveLength(3);
});

describe("marks", () => {
  const pts: Point[] = [[0, 0], [1, 1], [2, 0]];
  it("goes through its points, with a middle to pull between each two", () => {
    expect(linePath(pts, false)).toBe("M0,0L1,1L2,0");
    expect(linePath(pts, true)).toMatch(/^M0,0C.* 1,1C.* 2,0$/);
    expect(linePath(pts, true, true)).toBe("M0,0L1,1L2,0Z");
    expect(middles(pts, false)).toEqual([[1, [0.5, 0.5]], [2, [1.5, 0.5]]]);
    expect(middles(pts, true)[0][1][1]).toBeGreaterThan(0.5); // (on the curve, not the chord)
    expect(middles(pts, false, true).map(m => m[0])).toEqual([3, 1, 2]);
  });
  it("is reshaped by a point, a new point, or whole", () => {
    expect(reshaped(pts, "p1", [1, 1], [1, 2])).toEqual([[0, 0], [1, 2], [2, 0]]);
    expect(reshaped(pts, "m2", [0, 0], [1.5, 3])).toEqual([[0, 0], [1, 1], [1.5, 3], [2, 0]]);
    expect(reshaped(pts, "all", [0, 0], [1, 0])).toEqual([[1, 0], [2, 1], [3, 0]]);
  });
  it("keeps the points of a sketch that matter", () => {
    const line: Point[] = Array.from({ length: 50 }, (_, i) => [i, i < 25 ? 0 : i - 25]);
    expect(simplified(line, 0.5).length).toBeLessThan(5);
    expect(simplified([[0, 0], [5, 0], [0, 0]], 0.1)).toEqual([[0, 0], [5, 0], [0, 0]]);
  });
});

it("reads what is typed over a point of a line", () => {
  expect([" 2.5 ", "-1e3", "", "blank", "–", "two", "Infinity"].map(typedValue)).toEqual([2.5, -1000, "", null, null, undefined, undefined]);
});

it("shows grey as one lightness, and white as white, to every kind of eye", () => {
  expect(colorMatrix(VISION.Greyscale).split(" ")).toHaveLength(20);
  for (const m of Object.values(VISION)) for (const i of [0, 3, 6]) expect(m[i] + m[i + 1] + m[i + 2]).toBeCloseTo(1, 4);
});
