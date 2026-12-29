// The ? dialog: keys, what the mouse does on each plot, and where each setting lives.
import { useLayoutEffect, useRef, useState } from "react";
import { CROSS, LAYERS, SCENE } from "./inspectorCards";

const KEYS: [string, string][] = [
  ["?", "This reference"],
  ["Ctrl+Z", "Undo a layer, view, layout, time or selection change (⌘Z on a Mac)"],
  ["Ctrl+Shift+Z or Ctrl+Y", "Redo"],
  ["Left, Right", "Previous or next output"],
  ["Home, End", "First or last output"],
  ["Space", "Play or pause"],
  ["Up, Down", "Level of the fill, or of the first contour while the Contours tab is open"],
  ["+ and −", "Zoom the plot in use, or else the selected map"],
  ["0", "Reset the plot in use, or else the selected map"],
  ["H", "Hide or show the controls"],
  ["Esc", "Stop the current tool or playback"],
];
const MOUSE: [string, string][] = [
  ["Wheel or pinch", "Zoom at the pointer, on maps, sections, soundings and 3D"],
  ["Drag", "Pan. In 3D, turn the view; right-drag or Shift-drag pans it"],
  ["Shift-drag", "Zoom to a box, on maps, sections and soundings"],
  ["Double-click", "Reset the plot"],
  ["A or B on a map", "Drag to move that end of the section"],
  ["⠿ on a view's header", "Drag onto another view to swap or move them"],
  ["Colour bar", "Drag to move it; click a limit to type a new one"],
];
/** What to look for, the inspector card that has it, its tab, and the heading to open there. */
export type Place = { what: string; card: string; tab?: string; heading?: string };
export const PLACES: Place[] = [
  { what: "Field, level, colorbar (palette), its limits and log colours", card: LAYERS, tab: "fill" },
  { what: "Filled contours, more fills on top, opacity and masks", card: LAYERS, tab: "fill" },
  { what: "Contour lines: up to five fields, colours, labels", card: LAYERS, tab: "contours" },
  { what: "Vectors: up to four layers of wind arrows, barbs and streamlines, horizontal vorticity, baroclinic generation", card: LAYERS, tab: "wind" },
  { what: "Link or free a map's time, window, storm, cursor or scale (map 2 on)", card: LAYERS, tab: "links" },
  { what: "Save a set of layers to use again", card: LAYERS, heading: "Layer groups" },
  { what: "Coordinate grid, coastlines and borders, docked colour bars", card: LAYERS, heading: "All maps" },
  { what: "Copy a contour or vectors to other maps, the section or 3D (Also show on…)", card: LAYERS, tab: "contours" },
  { what: "Section fills, height range, differences and mask", card: CROSS, tab: "fill" },
  { what: "Section contours", card: CROSS, tab: "contours" },
  { what: "Section in-plane vectors", card: CROSS, tab: "vectors" },
  { what: "3D surfaces, thresholds and resolution", card: SCENE, tab: "surfaces" },
  { what: "3D camera, top, vertical exaggeration, lighting and inset map", card: SCENE, tab: "camera" },
  { what: "3D volume (colors, range) and floor fill (height)", card: SCENE, tab: "volume" },
  { what: "3D surface wind arrows and streamlines", card: SCENE, tab: "winds" },
  { what: "Swaths over time and expressions of fields", card: ".analysis" },
  { what: "Track a storm, follow it, storm-relative winds", card: ".tracking" },
  { what: "Time series, profiles and histograms over a region", card: ".regional" },
  { what: "Select parcels and plot their histories", card: ".parcels" },
  { what: "Pressure decomposition", card: ".pressure" },
  { what: "Save or load the whole investigation, PNG and Figures files", card: ".export-section" },
  { what: "Save the arrangement of views as a file", card: ".export-section", heading: "Reusable layout" },
  { what: "Playback, colours held while playing, default layout", card: ".settings-section", heading: "Preferences" },
  { what: "Cache, readers, map pixels and your own fields file", card: ".settings-section", heading: "atmo3d settings" },
];
// Cards that need something drawn first, and how to get it.
const NEEDS: Record<string, string> = { [CROSS]: "Draw a cross-section first (rail)", [SCENE]: "Open the 3D view first (rail)" };

/** The places matching every word typed, without the tools this dataset does not offer. */
export function findPlaces(text: string, tools: string[]) {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  return PLACES.filter(p => (p.card in NEEDS || tools.includes(p.card)) &&
    words.every(w => (p.what + " " + (p.heading ?? "") + " " + (p.tab ?? "")).toLowerCase().includes(w)));
}

/** cards: the inspector cards that can be shown now; tools: those the dataset can ever show. */
export function Help({ cards, tools, show, close }: {
  cards: string[]; tools: string[]; show: (place: Place) => void; close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [text, setText] = useState("");
  const search = useRef<HTMLInputElement>(null);
  useLayoutEffect(() => { dialog.current!.showModal(); search.current!.focus(); }, []);
  const found = findPlaces(text, tools);
  const table = (title: string, rows: [string, string][]) => <section><h3>{title}</h3><dl>
    {rows.map(([key, what]) => <div key={key}><dt><kbd>{key}</kbd></dt><dd>{what}</dd></div>)}</dl></section>;
  return <dialog className="picker help" ref={dialog} onClose={close} aria-label="Shortcuts and where things are">
    <header><strong>Shortcuts and where things are</strong>
      <button onClick={() => dialog.current!.close()}>Close</button></header>
    <div className="help-body">
    <div>{table("Keys", KEYS)}{table("Mouse on the plots", MOUSE)}</div>
    <section><h3>Find a setting</h3>
      <input ref={search} type="search" placeholder="contours, export, mask…" aria-label="Find a setting" value={text} onChange={e => setText(e.target.value)} />
      <ul>{found.map(p => <li key={p.what}><span>{p.what}</span>
        {cards.includes(p.card) ? <button onClick={() => { dialog.current!.close(); show(p); }}>Show</button> : <small>{NEEDS[p.card] ?? "Not with this layout"}</small>}</li>)}
        {!found.length && <li>Nothing matches. Fields are in the field list on any layer.</li>}</ul></section>
    </div>
  </dialog>;
}
