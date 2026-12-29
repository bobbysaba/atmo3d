import { expect, it } from "vitest";
import { findPlaces, PLACES } from "./Help";
import { CARDS } from "./inspectorCards";

it("names only cards that exist, and leaves out tools the dataset lacks", () => {
  expect(PLACES.filter(p => !CARDS.includes(p.card))).toEqual([]);
  const places = findPlaces("", [".layer-title"]);
  expect(places.some(p => p.card === ".parcels")).toBe(false);
  expect(places.some(p => p.card === ".section-view")).toBe(true);
});

it("finds by every word typed, in any case", () => {
  expect(findPlaces("Barbs", CARDS).map(p => p.tab)).toEqual(["wind"]);
  expect(findPlaces("section mask", CARDS).map(p => p.card)).toEqual([".section-view"]);
});
