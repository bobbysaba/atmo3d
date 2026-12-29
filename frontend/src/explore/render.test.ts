// The whole page rendered once, without a browser, in the states a query can open it in.  Effects do not run
// here: what is drawn on the canvases is the browser test's (tests/core/test_explore_browser.py).
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, test, vi } from "vitest";
import type { MapQuery, RunInfo } from "../shared/api";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });
vi.stubGlobal("location", new URL("http://localhost:5007/"));
vi.stubGlobal("document", { hidden: false });
let query: Partial<MapQuery> = {};
vi.mock("./exploreStart", async (original) => {
  const start = await original<typeof import("./exploreStart")>();
  return { ...start, initialQuery: (run: RunInfo) => ({ ...start.initialQuery(run), ...query }) };
});
const { Explore } = await import("./App");

const field = (name: string, ndim: number) => ({ name, ndim, group: "Wind", label: name, units: "m/s" });
const axis = Array.from({ length: 11 }, (_, i) => i * 2 - 10);
const run = (more: Partial<RunInfo> = {}): RunInfo => ({ version: 1, source: "s1", path: "/d/run", name: "run", model: "cm1", timing: false,
  times: [0, 60, 120, 180], time_labels: ["0", "1", "2", "3"], z: [0.1, 1, 3, 8], nk: 4, xh: axis, yh: axis,
  extent: [-10, 10, -10, 10], start: 1, fill: "w", contour: "th", fields: [field("w", 3), field("th", 3), field("cref", 2)],
  wind_frames: ["ground"], tools: [], capabilities: { grid: true, soundings: true, pdecomp: false }, track_metrics: {},
  native_parcels: true, ...more });

const second = { field: "th", k: 1 }, line: MapQuery["line"] = [-5, -5, 5, 5];
const other = run({ source: "s2" });
const states: [string, number, Partial<MapQuery>, Partial<RunInfo>?][] = [ // (its maps and other views)
  ["one map", 1, {}],
  ["a field without levels", 1, { fill: "cref" }],
  ["three maps, one of another run", 3, { mode: "linked", second: { ...second, hold: 2 }, extra: [{ field: "w", k: 2, folder: "/d/other" }] }],
  ["a section", 1, { line, section: "w" }],
  ["3D of an area", 2, { scene: true, sceneBox: [-4, 4, -4, 4], line, section: "w", stream: { frame: "ground", n: 9, z: 1 } }],
  ["overlays and bands", 1, { bands: 15, overlays: [{ ...second, opacity: 0.5, hidden: false }] }],
  ["an expression", 1, { analysis: { expr: "w*2", units: "m/s" } }],
  ["a comparison", 1, { comparison: { run: other, percent: false } }],
  ["a comparison as three maps", 3, { comparison: { run: other, percent: true, triptych: true } }],
  ["an ensemble", 1, { ensemble: { id: "e", folders: ["/d/b"], stat: "mean", minimum: 1, threshold: 0, above: true, percentile: 50 } }],
  ["a section and 3D of radar sweeps", 2, { scene: true, line, section: "refl", contour: "", surfaces: [{ field: "refl", iso: 30, color: "#7dd3fc", opacity: 1 }] },
    { z: undefined, xh: undefined, yh: undefined, scene_layers: true, native_parcels: false, track_metrics: undefined, wind_frames: [],
      capabilities: { native_polar: true, sampled: true }, fields: [field("refl", 3)], fill: "refl", contour: "" }],
  ["a run of one level with no tools", 1, {}, { z: undefined, nk: 1, native_parcels: false, track_metrics: undefined, capabilities: {},
    fields: [field("cref", 2)], fill: "cref", contour: "" }],
];
test.each(states)("renders %s", (_, views, opened, more) => {
  query = opened;
  const page = renderToStaticMarkup(createElement(Explore, { run: run(more), replace: () => {} }));
  expect(page.match(/class="pane( tile)?"/g)).toHaveLength(views);
});
