import { expect, it } from "vitest";
import { clampLevel, levelText, stepLevel, validLevel } from "./level";
import { ticks } from "../explore/plotZoom";
import { cell } from "../explore/TimeHeight";

const z = [0.1, 1, 2, 4];
it("steps, names and checks model levels, heights and column extremes", () => {
  const run = { nk: 4, z };
  expect([stepLevel(3, 1, run), stepLevel(0, -1, run), stepLevel("max", 1, run)]).toEqual([3, 0, "max"]);
  expect([stepLevel("1.1km", 1, run), stepLevel("1.1km", -1, run), stepLevel("4msl", 1, run), stepLevel("0km", -1, run)])
    .toEqual(["1.25km", "1km", "4msl", "0km"]);
  expect([levelText(1, z), levelText("1.5km", z), levelText("1.5msl", z), levelText("min", z), levelText(2)])
    .toEqual(["1.00 km", "1.5 km AGL", "1.5 km MSL", "column min", "sweep 2"]);
  expect([0, 3, "max", "2.5km"].every(k => validLevel(k, 4))).toBe(true);
  expect([4, -1, 1.5, "km", "x", null].some(k => validLevel(k, 4))).toBe(false);
  expect([clampLevel(9, 4), clampLevel("9km", 4)]).toEqual([3, "9km"]);
});

it("puts round ticks inside the axis and finds the cell under the pointer", () => {
  expect(ticks(0, 15)).toEqual([0, 5, 10, 15]);
  expect(ticks(0.3, 1.1)).toEqual([0.4, 0.6, 0.8, 1]);
  expect(ticks(2, 2)).toEqual([2]);
  expect([-0.1, 0, 0.3, 0.99, 1].map(f => cell([0, 0.25, 0.5, 1], f))).toEqual([0, 0, 1, 2, 2]);
});
