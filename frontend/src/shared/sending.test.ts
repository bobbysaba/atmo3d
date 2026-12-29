import { expect, it } from "vitest";
import type { MapQuery, ParcelSet } from "./api";
import type { Chart, Made } from "../explore/Regional";
import type { Track } from "../explore/Tracking";
import { moved, parcelLayers, plotChoices, plotsView, sectionView, soundingsView, stormTrack } from "./sending";

const at = { t: 1, time: 60 };
const track = { 0: { x: 1, y: 2 }, 1: { x: 3, y: 4 } } as unknown as Track;
const made = (what: Made["what"], more = {}): Made => ({ source: "s", field: "w", level: 0, conditions: [], statistic: "max", threshold: 0,
  what, own: true, t: { t: 0, time: 0 }, ...more });
const chart = (id: number, made?: Made) => ({ id, title: "Plot " + id, values: [1, null], made }) as unknown as Chart;

it("sends the active and compared parcel sets by their exact ids", () => {
  const set = (name: string, more = {}) => ({ name, ids: [3, 1], time: 0, ...more }) as unknown as ParcelSet;
  const ids = parcelLayers(set("A"), [set("B")], 60);
  expect(ids.map(p => [p.name, p.ids, p.selected, p.sample])).toEqual([["A", [3, 1], 0, 60], ["B", [3, 1], 0, 60]]);
  expect(parcelLayers(undefined, [], 60)).toEqual([]);
});

it("sends plots as they were made, with the track they followed", () => {
  const follow = made("series", { follow: { radius: 5, fixes: track }, storm: "Storm 2" });
  const view = plotsView(at, [chart(1, follow)]);
  expect(view.track).toEqual({ name: "Storm 2", fixes: { 0: { x: 1, y: 2 }, 1: { x: 3, y: 4 } } });
  expect(view.plots[0]).toMatchObject({ title: "Plot 1", values: [1, null], follow: { radius: 5 } });
  expect(view.plots[0]).not.toHaveProperty("storm");
  expect(() => plotsView(at, [chart(1)])).toThrow("Compute it again");
  expect(plotsView({ t: 9, time: 9 }, [chart(1, made("distribution"))])).toMatchObject({ t: 0, time: 0 });
  expect(plotChoices([chart(2, made("series")), chart(1, made("series")), chart(3, made("profile"))]).map(c => c.charts.map(x => x.id)))
    .toEqual([[1, 2], [2], [1], [3]]);
});

it("waits for a drawn section, and refuses a sounding with a gap", () => {
  expect(() => sectionView(at, {}, [0, 0, 1, 1], {} as MapQuery)).toThrow("Wait");
  expect(() => soundingsView(at, [{ t: 1, x: 0, y: 0, gap: "Outside the grid" }])).toThrow("Outside the grid");
});

it("says when a kept track differs from the storm's now", () => {
  const points: [number, number, number][] = [[0, 1, 2], [60, 3, 4]];
  expect(moved(points, track, [0, 60])).toBe(false);
  expect(moved(points, { ...track, 1: { ...track[1], x: 3.5 } }, [0, 60])).toBe(true);
  expect(moved(points, { 0: track[0] }, [0, 60])).toBe(true);
  expect(stormTrack({ name: "Storm 1", track: {} })).toBeUndefined();
});
