import { expect, it } from "vitest";
import type { MapQuery } from "../shared/api";
import { record, redo, steps, undo, type Moment, type Trail } from "./history";
import { splitPanel, insertId, workspace } from "./workspace";

const q: MapQuery = { t: 0, fill: "dbz", fk: 0, contour: "", ck: 0, levels: "", maxpix: 900 };
const start: Moment = { q, ws: workspace(1) };
const walk = (...moments: Moment[]) => moments.reduce<Trail<Moment> | undefined>(record, undefined)!;

it("steps back and forward, and a new change drops the redo steps", () => {
  const w = { ...start, q: { ...q, fill: "w" } }, split = { q: splitPanel(w.q, 0), ws: insertId(w.ws, 0, "row") };
  const trail = walk(start, w, split);
  expect(steps(trail)).toEqual({ undo: "layout change", redo: undefined });
  const back = undo(trail)!;
  expect(back.present).toBe(w);
  expect(steps(back)).toEqual({ undo: "layer change", redo: "layout change" });
  expect(redo(back)!.present).toBe(split);
  expect(undo(undo(back)!)).toBeUndefined();
  expect(redo(record(back, { ...w, q: { ...w.q, fk: 3 } }))).toBeUndefined();
});

it("joins time steps in a row, but not across an undo", () => {
  const at = (t: number, fill = "dbz") => ({ ...start, q: { ...q, t, fill } });
  const trail = walk(start, at(1), at(2), at(3));
  expect(trail.past).toEqual([start]);
  const back = undo(walk(start, at(1), at(1, "w")))!;
  expect(record(back, at(5)).past).toHaveLength(2);
});

it("ignores equal copies, camera rounding and which map is edited", () => {
  const camera = { position: [0, -20, 10], target: [0, 0, 0] };
  const trail = walk({ ...start, camera });
  expect(record(trail, { q: { ...q, view: undefined }, ws: { ...start.ws }, camera: { ...camera, position: [1e-9, -20, 10] } })).toBe(trail);
  const focused = record(trail, { ...start, camera, ws: { ...start.ws, selected: "p9" } });
  expect(focused.past).toHaveLength(0);
  expect(focused.present.ws.selected).toBe("p9");
  expect(steps(record(trail, { ...start, camera: { ...camera, position: [5, -20, 10] } })).undo).toBe("view change");
});

it("calls a section's zoom a view change and its move a layout change", () => {
  const dock = { position: "dock", previous: "dock", size: 35 };
  const at = (sectionView: typeof dock & { zoom?: [number, number, number, number] }) => ({ ...start, sectionView });
  expect(steps(walk(at(dock), at({ ...dock, zoom: [0, 1, 0, 0.5] }))).undo).toBe("view change");
  expect(steps(walk(at(dock), at({ ...dock, position: "float" }))).undo).toBe("layout change");
});
