import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { InspectorHead } from "./Inspector";
import { CARDS, CROSS, LAYERS, SCENE, packageCard, sectionOf, shownCard, shownPart } from "./inspectorCards";
import { DEFAULTS, loadPrefs } from "./Preferences";

const none = () => {};
const PARTS = [{ key: "fill", label: "Fill" }, { key: "contours", label: "Contours", note: 2 }];
const head = (shown: string, toolName?: string) => renderToStaticMarkup(<InspectorHead shown={shown} toolName={toolName}
  views={[{ key: "a", label: "Map 1", on: false, choose: none }, { key: "b", label: "Map 2", on: shown !== SCENE, choose: none },
    { key: "scene", label: "3D", on: shown === SCENE, choose: none }]} parts={PARTS} part="contours" setPart={none}
  choose={none} pinned={false} left={false} dock={none} pin={none} close={none} />);
const pressed = (html: string) => [...html.matchAll(/<button aria-pressed="true"[^>]*>([^<]+)</g)].map(m => m[1]);

it("sorts every card into views, tools, export and settings", () => {
  for (const tool of [".analysis", ".tracking", ".regional", ".parcels", ".pressure"])
    expect(sectionOf(tool)).toBe("tools");
  expect([LAYERS, SCENE, CROSS, ".export-section", ".settings-section"].map(sectionOf)).toEqual(["views", "views", "views", "export", "settings"]);
});

it("falls back to the selected map for a card not offered", () => {
  const tools = [".tracking", ".regional"];
  expect(shownCard(".regional", tools, [])).toBe(".regional");
  expect(shownCard(".analysis", tools, [])).toBe(LAYERS); // (e.g. swath during a comparison)
  expect(shownCard(SCENE, tools, [CROSS])).toBe(LAYERS); // (3D closed)
  expect(shownCard(SCENE, tools, [SCENE])).toBe(SCENE);
  expect(shownCard(CROSS, tools, [SCENE])).toBe(LAYERS); // (section closed)
  expect(shownCard(CROSS, tools, [CROSS])).toBe(CROSS);
  expect(shownCard(".settings-section", tools, [])).toBe(".settings-section");
  expect(shownCard(packageCard("sweeps"), [packageCard("sweeps")], [])).toBe(".package-sweeps");
  expect(shownCard(packageCard("sweeps"), tools, [])).toBe(LAYERS); // (another data type's run)
  expect(shownCard(".gone", tools, [SCENE, CROSS])).toBe(LAYERS);
});

it("marks the view being edited and its tab, or names the open tool", () => {
  expect(pressed(head(LAYERS))).toEqual(["Map 2", "Contours"]);
  expect(pressed(head(SCENE))).toEqual(["3D", "Contours"]);
  expect(pressed(head(".regional", "Time series"))).toEqual([]);
  expect(head(".regional", "Time series")).toContain('class="tool-name">Time series<');
  expect(pressed(head(".export-section"))).toEqual(["Export"]);
  expect(head(LAYERS)).toContain("<small> 2</small>");
});

it("keeps the open tab across views, or the first one a view has", () => {
  expect(shownPart("contours", PARTS)).toBe("contours");
  expect(shownPart("links", PARTS)).toBe("fill"); // (map 1 has no links)
});

it("remembers the open section per browser and drops an unknown one", () => {
  const store: Record<string, string> = {};
  const storage = { getItem: (k: string) => store[k] ?? null };
  expect(loadPrefs(storage).section).toBe(LAYERS);
  for (const card of CARDS) {
    store["atmo3d.preferences"] = JSON.stringify({ section: card });
    expect(loadPrefs(storage).section).toBe(card);
  }
  store["atmo3d.preferences"] = JSON.stringify({ section: ".nope" });
  expect(loadPrefs(storage)).toEqual(DEFAULTS);
});
