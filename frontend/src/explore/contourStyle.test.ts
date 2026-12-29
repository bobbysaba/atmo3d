import { expect, it } from "vitest";
import { CONTOUR_STYLE, mapTransfer, mapUrl, parseMap, type Layer, type MapQuery } from "../shared/api";
import { nextContour } from "./ContourLook";
import { restore, settings, validContourStyle } from "./explore";
import { applyGroup, groupOf } from "./layerGroups";
import { closePanel, contourList, contourStyleOnly, panelQuery, rangeOnly, splitPanel, stepOnly, updatePanel, viewOnly, withContours } from "./workspace";

const run = { path: "/demo", model: "example", nk: 2, times: [0, 600], z: [0.1, 0.3],
  fields: [{ name: "w", label: "Wind", group: "Wind", units: "m/s", ndim: 3 },
    { name: "thpert", label: "θ′", group: "Thermo", units: "K", ndim: 3 }] };
const q: MapQuery = { mode: "map", t: 1, fill: "w", fk: 0, contour: "w", ck: 1, levels: "-10:10:5", maxpix: 900 };
const view = { x0: -10, x1: 5, y0: 0, y1: 12 };
const pink = { color: "#f472b6", lw: 2.5, neg_dashed: false, clabel: false };

it("tells a fixed range or a time step from any other change", () => {
  const two = splitPanel(q, 0), ranged = updatePanel(two, 1, { ...panelQuery(two, 1), bounds: [0, 5] });
  expect(rangeOnly(q, { ...q, bounds: [0, 5] })).toBe(true);
  expect(rangeOnly(two, ranged)).toBe(true);
  expect(rangeOnly(q, { ...q })).toBe(false);
  expect(rangeOnly(q, { ...q, bounds: [0, 5], cmap: "turbo" })).toBe(false);
  expect(rangeOnly(q, { ...q, bounds: [0, 5], t: 0 })).toBe(false);
  expect(stepOnly(q, { ...q, t: 0, motion: [1, 2] })).toBe(true);
  expect(stepOnly(q, { ...q, t: 0, fk: 1 })).toBe(false);
  expect(stepOnly(q, { ...q, t: 0, bounds: [0, 5] })).toBe(false);
});

it("defaults to today's look: white 1.5 px, dashed negatives, labelled", () => {
  expect(CONTOUR_STYLE).toEqual({ color: "#f2f7ff", lw: 1.5, neg_dashed: true, clabel: true });
});

it("restyling needs no map request; anything else does", () => {
  expect(contourStyleOnly(q, { ...q, contourStyle: pink })).toBe(true);
  expect(contourStyleOnly(q, { ...q, contourStyle: pink, t: 0 })).toBe(false);
  expect(contourStyleOnly(q, { ...q })).toBe(false);
  const two = splitPanel(q, 0);
  expect(viewOnly(two, { ...two, view: [0, 1, 0, 1] })).toBe(true);
  expect(viewOnly(two, { ...two, view: [0, 1, 0, 1], t: two.t + 1 })).toBe(false);
  expect(contourStyleOnly(two, updatePanel(two, 1, { ...panelQuery(two, 1), contourStyle: pink }))).toBe(true);
  expect(contourStyleOnly(two, updatePanel(two, 1, { ...panelQuery(two, 1), contourStyle: pink, levels: "5" }))).toBe(false);
});

it("keeps each map's look separately", () => {
  const two = updatePanel(splitPanel({ ...q, contourStyle: pink }, 0), 1, { ...panelQuery(splitPanel(q, 0), 1), contourStyle: undefined });
  expect(two.contourStyle).toEqual(pink);
  expect(panelQuery(two, 1).contourStyle).toBeUndefined();
});

it("saves and restores the look, opens older files, rejects a broken one", () => {
  const saved = JSON.stringify(settings(run, { ...q, contourStyle: pink }, view));
  expect(restore(saved, run, 900).query.contourStyle).toEqual(pink);
  expect(restore(JSON.stringify(settings(run, q, view)), run, 900).query.contourStyle).toBeUndefined();
  for (const bad of [{ ...pink, color: "red" }, { ...pink, lw: 0 }, { color: "#ffffff" }, { ...pink, extra: 1 }])
    expect(() => restore(JSON.stringify({ ...JSON.parse(saved), contourStyle: bad }), run, 900)).toThrow();
  expect(validContourStyle(undefined)).toBe(true);
});

it("layer groups carry the look", () => {
  const group = groupOf("Pink w", { ...q, contourStyle: pink }, run);
  expect((applyGroup(group, q, { ...run, wind_frames: [] }) as MapQuery).contourStyle).toEqual(pink);
});

it("sends a restyled look to Figures in its names, white as the figure default", () => {
  const fill: Layer = { kind: "fill", field: "w", label: "w", units: "m/s", k: 1, z: 0.3, lo: -10, hi: 10, values: new Float32Array([0]) };
  const contour: Layer = { ...fill, kind: "contour", levels: [-5, 5] };
  const box = { x0: 0, x1: 1, y0: 0, y1: 1 };
  expect(mapTransfer("run", { t: 1, time: 600, layers: [fill, contour] }, box).contour)
    .toEqual({ field: "w", k: 1, levels: [-5, 5] });
  expect(mapTransfer("run", { t: 1, time: 600, layers: [fill, contour] }, box, undefined, undefined, [pink]).contour)
    .toMatchObject({ color: "#f472b6", lw: 1.875, neg_dashed: false, clabel: false });
  expect(mapTransfer("run", { t: 1, time: 600, layers: [fill, contour] }, box, undefined, undefined, [CONTOUR_STYLE]).contour?.color)
    .toBeUndefined();
});

// Stage 2: more than one contour.
const theta = { field: "thpert", k: 0, levels: "-2, -1", style: { ...CONTOUR_STYLE, color: "#60a5fa" } };
const both = withContours(q, [...contourList(q), theta]);

it("keeps the first contour in place and the rest as a list", () => {
  expect(both).toMatchObject({ contour: "w", ck: 1, levels: "-10:10:5", contours: [theta] });
  expect(contourList(both)).toEqual([{ field: "w", k: 1, levels: "-10:10:5", style: undefined }, theta]);
  const promoted = withContours(both, contourList(both).slice(1));
  expect(promoted).toMatchObject({ contour: "thpert", ck: 0, levels: "-2, -1", contourStyle: theta.style, contours: undefined });
  expect(withContours(promoted, [])).toMatchObject({ contour: "", contours: undefined });
});

it("asks for the further contours only, without their looks", () => {
  const url = new URL(mapUrl(both), "http://x/");
  expect(JSON.parse(url.searchParams.get("contours")!)).toEqual([{ field: "thpert", k: 0, levels: "-2, -1" }]);
  expect(new URL(mapUrl(q), "http://x/").searchParams.has("contours")).toBe(false);
});

it("restyling a further contour needs no request; changing its levels does", () => {
  const blue = withContours(both, [contourList(both)[0], { ...theta, style: pink }]);
  expect(contourStyleOnly(both, blue)).toBe(true);
  expect(contourStyleOnly(both, withContours(both, [contourList(both)[0], { ...theta, levels: "1" }]))).toBe(false);
});

it("gives each map its own list; closing map 1 does not leak its contours", () => {
  const two = splitPanel(both, 0);
  expect(panelQuery(two, 1).contours).toEqual([theta]);
  const own = updatePanel(two, 1, withContours(panelQuery(two, 1), []));
  expect(own.contours).toEqual([theta]);
  expect(panelQuery(own, 1)).toMatchObject({ contour: "", contours: undefined });
  expect(closePanel(own, 0)).toMatchObject({ contour: "", contours: undefined, contourStyle: undefined });
});

it("saves, restores and groups the list; rejects a bad entry", () => {
  const saved = JSON.stringify(settings(run, both, view));
  expect(restore(saved, run, 900).query.contours).toEqual([theta]);
  for (const bad of [[{ ...theta, field: "nope" }], [{ ...theta, levels: "5,,x" }], [{ ...theta, k: 9 }], [], Array(5).fill(theta)])
    expect(() => restore(JSON.stringify({ ...JSON.parse(saved), contours: bad }), run, 900)).toThrow();
  expect(() => restore(JSON.stringify({ ...JSON.parse(saved), contour: "", contours: [theta] }), run, 900)).toThrow();
  const group = groupOf("Two", both, run);
  expect((applyGroup(group, q, { ...run, wind_frames: [] }) as MapQuery).contours).toEqual([theta]);
});

it("picks the next unused colour", () => {
  expect(nextContour(contourList(q)).color).toBe("#60a5fa");
  expect(nextContour(contourList(both)).color).toBe("#f472b6");
});

it("reads each contour's arrays and sends every contour to Figures", () => {
  const head = { version: 1, source: "s", session: "x", rev: 0, t: 1, layers: [
    { kind: "contour", field: "w", k: 1 }, { kind: "contour", field: "thpert", k: 0, array: "contour1", levels: [-1] }],
    arrays: [{ name: "contour:values", offset: 0, shape: [1] }, { name: "contour1:values", offset: 1, shape: [1] }] };
  const json = new TextEncoder().encode(JSON.stringify(head)), pad = (4 - (4 + json.length) % 4) % 4;
  const buf = new ArrayBuffer(4 + json.length + pad + 8), view = new DataView(buf);
  view.setUint32(0, json.length + pad, true);
  new Uint8Array(buf, 4).set(json); new Uint8Array(buf, 4 + json.length, pad).fill(32);
  new Float32Array(buf, 4 + json.length + pad, 2).set([1.5, -2.5]);
  const data = parseMap(buf, "s", "x", 0, 1);
  expect(data.layers.map(l => l.values[0])).toEqual([1.5, -2.5]);
  const fill: Layer = { kind: "fill", field: "w", label: "w", units: "m/s", k: 1, z: 0.3, lo: -10, hi: 10, values: new Float32Array([0]) };
  const frame = mapTransfer("run", { t: 1, time: 600, layers: [fill, ...data.layers] }, { x0: 0, x1: 1, y0: 0, y1: 1 }, undefined, undefined, [undefined, theta.style]);
  expect(frame.contour).toEqual({ field: "w", k: 1, levels: undefined });
  expect(frame.contours).toEqual([{ field: "thpert", k: 0, levels: [-1], color: "#60a5fa", lw: 1.125, neg_dashed: true, clabel: true }]);
});
