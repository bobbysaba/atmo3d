import { expect, it } from "vitest";
import { DEFAULTS, loadPrefs, savePrefs, stepRate } from "./Preferences";

it("keeps valid preferences and resets damaged ones one at a time", () => {
  const store: Record<string, string> = {};
  const storage = { getItem: (k: string) => store[k] ?? null, setItem: (k: string, v: string) => { store[k] = v; } };
  expect(loadPrefs(storage)).toEqual(DEFAULTS);
  savePrefs({ ...DEFAULTS, frameMiB:0, preview:true, holdRange:true, speed: 600, end: "loop", interval: 30, side: "left" }, storage);
  expect(loadPrefs(storage)).toMatchObject({ frameMiB:0, preview:true, holdRange:true, speed: 600, end: "loop", interval: 30, side: "left" });
  store["atmo3d.preferences"] = JSON.stringify({ frameMiB:-1, preview:"false", holdRange:1, speed: 7, end: "loop", interval: 2, grid: "yes", side: "up" });
  expect(loadPrefs(storage)).toEqual({ ...DEFAULTS, end: "loop" });
  store["atmo3d.preferences"] = "{";
  expect(loadPrefs(storage)).toEqual(DEFAULTS);
});

it("rates only the recent run of steps", () => {
  expect(stepRate([{ at: 0 }, { at: 500 }])).toBeUndefined();
  // a pause of 20 s ends the earlier run; then three steps 500 ms apart: 2 per second
  expect(stepRate([{ at: 0 }, { at: 100 }, { at: 20100 }, { at: 20600 }, { at: 21100 }])).toBe(2);
});
