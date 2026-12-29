import { expect, it } from "vitest";
import { applyGroup, groupOf, loadGroups, saveGroups } from "./layerGroups";
import type { MapQuery } from "../shared/api";

const field = (name: string, ndim = 3) => ({ name, label: name, units: "", group: "", ndim });
const run = { fields: [field("dbz"), field("w"), field("cref", 2)], z: [0.1, 1, 3], nk: 3, wind_frames: ["ground"] };
const q: MapQuery = { t: 0, fill: "dbz", fk: 1, contour: "w", ck: 2, levels: "5, 15", maxpix: 900,
  overlays: [{ field: "cref", k: 1, opacity: 0.5, hidden: false }], wind: { frame: "ground", k: 1, style: "arrows" } };

it("reapplies a group by height on another grid and reports missing fields", () => {
  const group = groupOf("storm view", q, run);
  const other = { ...run, z: [0.5, 1.1, 2.9, 6], nk: 4 };
  const applied = applyGroup(group, { ...q, fill: "w", fk: 0, analysis: { expr: "dbz", units: "" } }, other) as MapQuery;
  expect([applied.fill, applied.fk, applied.contour, applied.ck, applied.analysis]).toEqual(["dbz", 1, "w", 2, undefined]);
  expect(applied.overlays?.[0].k).toBe(1);
  expect(applyGroup({ ...group, contour: "theta" }, q, run)).toEqual(["theta"]);
  expect(applyGroup({ ...group, wind: { frame: "grid", k: 0, style: "barbs" } }, q, run)).toEqual(["wind (grid)"]);
});

it("keeps groups in storage and ignores damaged entries", () => {
  const store: Record<string, string> = {};
  const storage = { getItem: (k: string) => store[k] ?? null, setItem: (k: string, v: string) => { store[k] = v; } };
  saveGroups([groupOf("a", q, run)], storage);
  expect(loadGroups(storage).map(g => g.name)).toEqual(["a"]);
  store["atmo3d.layerGroups"] = "{bad";
  expect(loadGroups(storage)).toEqual([]);
  store["atmo3d.layerGroups"] = JSON.stringify([{ name: 1 }, null, { name: "b", fill: "w" }]);
  expect(loadGroups(storage).map(g => g.name)).toEqual(["b"]);
});

it("keeps a group's filled-contour bands and drops an invalid count", () => {
  const group = groupOf("banded", { ...q, bands: 25 }, run);
  expect((applyGroup(group, q, run) as MapQuery).bands).toBe(25);
  expect((applyGroup({ ...group, bands: 99 }, q, run) as MapQuery).bands).toBeUndefined();
});
