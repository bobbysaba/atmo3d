import { expect, it } from "vitest";
import { boxOf, kept, panBy, validWindow, WHOLE, zoomAt, zoomKey } from "./plotZoom";

it("zooms about the pointer, stays inside the plot and comes back whole", () => {
  const near = zoomAt(WHOLE, 0.5, 0.25, 0);
  expect(near).toEqual([0.125, 0.625, 0, 0.5]);
  expect(kept(near)).toEqual(near);
  expect(kept(zoomAt(near, 10, 0.9, 0.9))).toBeUndefined();
  const least = zoomAt(WHOLE, 1e-9);
  expect(least[1] - least[0]).toBeCloseTo(0.02);
});

it("pans with the drag up to the edges", () => {
  expect(panBy([0.25, 0.75, 0.5, 1], 0.5, 0.5)).toEqual([0, 0.5, 0.25, 0.75]);
  expect(panBy(WHOLE, 0.3, 0.3)).toEqual(WHOLE);
});

it("zooms to a box drawn in any direction", () => {
  expect(boxOf([0, 0.5, 0, 1], [1.4, 0.5], [0.5, 0])).toEqual([0.25, 0.5, 0, 0.5]);
});

it("leaves the browser's zoom keys alone and rejects damaged windows", () => {
  const key = { ctrlKey: false, metaKey: false, altKey: false };
  expect([zoomKey({ ...key, key: "0" }), zoomKey({ ...key, key: "a" }), zoomKey({ ...key, key: "+", ctrlKey: true })]).toEqual([0, undefined, undefined]);
  expect([validWindow(WHOLE), validWindow([0.5, 0.2, 0, 1]), validWindow([0, 1, 0])]).toEqual([true, false, false]);
});
