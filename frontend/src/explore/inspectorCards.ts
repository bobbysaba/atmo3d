// What the inspector shows: a view's settings (a map's, the section's or the 3D view's), a tool
// opened from the rail, or one other card.
// Every card stays mounted; the inspector's data-tool attribute (the shown card's class)
// hides the others in CSS, so a background task survives a switch. (A data type's own tool is
// mounted while shown.)
export type Section = "views" | "tools" | "export" | "settings";
export const LAYERS = ".layer-title"; // the selected map's settings
export const SCENE = ".scene-section"; // the 3D view's settings
export const CROSS = ".section-view"; // the cross section's settings
export const TOOLS: Record<string, string> = {
  ".analysis": "Swath & expression", ".tracking": "Storm tracking", ".regional": "Time series & distributions",
  ".parcels": "Native parcels", ".pressure": "Pressure decomposition",
};
/** The card of a tool a data type adds (core/tools.py). */
export const packageCard = (key: string) => ".package-" + key;
const isTool = (card: string) => card in TOOLS || card.startsWith(".package-");
const PLACES: Record<string, Section> = { [LAYERS]: "views", [SCENE]: "views", [CROSS]: "views", ".export-section": "export", ".settings-section": "settings" };
export const SECTIONS: [string, string][] = [[".export-section", "Export"], [".settings-section", "Settings"]];
/** Every card a button or a saved preference may name. */
export const CARDS = [...Object.keys(PLACES), ...Object.keys(TOOLS)];

export const sectionOf = (card: string): Section => isTool(card) ? "tools" : PLACES[card] ?? "views";

/** The card to show: the 3D view or section once closed (open: those on screen), or a tool this dataset or mode does not
 * offer, falls back to the selected map. */
export const shownCard = (card: string, tools: string[], open: string[]) =>
  (isTool(card) ? !tools.includes(card) : !CARDS.includes(card)) || ((card === SCENE || card === CROSS) && !open.includes(card)) ? LAYERS : card;

/** One tab of a view's settings. note: what is on there (a count or a style), if anything. */
export type Part = { key: string; label: string; note?: string | number };
/** The tab to show: one the selected view lacks (Links on map 1) falls back to its first. */
export const shownPart = (part: string, parts: Part[]) => parts.some(p => p.key === part) ? part : parts[0].key;
