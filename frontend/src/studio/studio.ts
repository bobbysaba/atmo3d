// The Figures Studio's data and geometry, without React. The figure itself is the service's
// (api/studio.py); every place here is a fraction of the picture, from its upper left.
import type { Field } from "../shared/api";
import type { Bar } from "../shared/layoutTree";

export type Box = [left: number, right: number, top: number, bottom: number];
export type Point = [x: number, y: number];
export type Panel = { id: number; letter: string; kind: string; type: string; title: string; cell: [row: number, col: number, rows: number, cols: number];
  insets: number[]; layers: string[]; /** The view of Explore's it was sent from. */ sent?: string };
/** The storm track a run of the figure is on. here: the run open in Explore; explore: not from a file;
 * points: its fixes, if from Explore here; changed: its file has other fixes now. */
export type RunTrack = { run: string; label: string; here: boolean; explore: boolean; name: string; points: [number, number, number][]; none: boolean; changed: boolean };
export type Figure = { rev: number; note?: string; undo?: boolean; redo?: boolean; suptitle?: string;
  grid?: { widths: number[]; heights: number[] }; times?: { labels: string[]; at: number } | null; panels: Panel[];
  /** The kinds a panel can be; panels a smaller grid has no room for; what the last edit made (an inset: negative). */
  kinds: [label: string, kind: string][]; styles?: string[]; aside?: number; tracks?: RunTrack[]; pick?: number | null;
  /** The mark the last edit drew or changed, by its place in the figure's list. */ pick_mark?: number | null;
  /** With no figure open: the ones left open before, last first. */ earlier?: { name: string; path: string }[] };
export type Part = { box: Box; panel: number | null; part: string; panels: number[] };
/** An annotation shown in a panel. time: when it was drawn; held: that is another time than the panel's. */
export type Mark = { index: number; panel: number; kind: string; grips: Record<string, Point>; name: string; smooth: boolean;
  show: "all" | "hold" | "once"; time: string | null; held: boolean };
/** An end of an axis or colorbar that can be typed over (api/limits.py). end 0: the left or bottom one;
 * values: at both ends, falling where the axis does (pressure). note: what else a change reaches.
 * drawn: the figure has a number there. */
export type AxisEnd = { box: Box; panel: number; axis: "x" | "y" | "bar"; end: 0 | 1; values: [number, number]; note: string; drawn: boolean };
/** One preview: the picture and where everything in it is. boxes: insets (negative ids) come first. */
export type Picture = { url: string; rev: number; frame: number | null; size: [number, number]; inches: [number, number];
  secs: { read: number; draw: number }; missing: string[]; /** Where the figure's own code stopped. */ code_error: string; /** Panels with nothing in them yet: their boxes are their cells. */ undrawn: number[]; boxes: [number, Box][]; parts: Part[];
  cells: [row: number, col: number, box: Box][]; marks: Mark[]; limits: AxisEnd[] };
export type Edit =
  | { action: "place"; panel: number; row: number; col: number }
  | { action: "shares"; key: Axis; values: number[] | null }
  | { action: "key"; part: string; panel: number | null; inset?: number; location: string }
  | { action: "title"; panel: number | null; text: string }
  | { action: "limit"; panel: number; axis: AxisEnd["axis"]; end: 0 | 1; value: number; frame: number | null }
  | { action: "mark"; index: number; panel: number; grip: string; start: Point; end: Point; frame: number | null }
  | { action: "draw"; kind: string; front?: string; panel: number; points: Point[]; frame: number | null }
  | { action: "mark_do"; index: number; how: "remove" | "point" | "again" | "all" | "hold" | "once" | "end"; panel: number; point?: number; frame: number | null }
  | { action: "style"; name: string; how: "preset" | "own" | "keep"; replace?: boolean }
  | { action: "keep_time"; frame: number }
  | { action: "split"; panel: number; way: "across" | "down" }
  | { action: "merge"; panel: number; side: Side }
  | { action: "add"; kind: string; at: [row: number, col: number] | null }
  | { action: "panel"; panel: number; how: "copy" | "remove" | "kind"; kind?: string }
  | { action: "aside"; how: "back" | "forget" }
  | { action: "inset"; panel: number; start: Point; end: Point; frame: number | null }
  | { action: "track"; run: string; track?: { name: string; fixes: Record<string, { x: number; y: number }> } }
  | { action: "inset_do"; panel: number; inset: number; how: "remove" | "own" | "shared" }
  | { action: "do"; what: string; at: At; arg?: string | number | null }
  | ({ action: "fill" } & Filling)
  | { action: "values"; at: At; run: number; how: "set" | "add" | "back" | "reset"; key?: number; value?: number | null }
  | { action: "set"; at: At; row: string; value: unknown }
  | { action: "back"; at: At; rows: string[] }
  | { action: "layers"; at: At; how: "add" | "up" | "down" | "copy" | "remove"; type?: string };
/** A place in the figure, as the service names it (schema/where.py). */
export type At = { level: string; kind: string | null; pid: number | null; iid: number | null; item: number | string | null; layer: number | string | null; /** A row or column: every panel of its kind there. */ line?: string | null };
/** A button beside the settings, or a menu of what it can be done with (api/doing.py). */
export type Doing = { label: string; help: string; what: string; at: At; arg?: string | number | null; menu?: [string, string | number][] };
/** What the Fill form starts from (api/doing.py: filling). */
export type Filling = { rows: number; cols: number; row_dim: string; col_dim: string; run: string; runs: string[]; time_s: number | null; every: number;
  heights: string; zmode: string; fields: string[] };
/** A line's values, a run at a time (api/doing.py: values). */
export type LineValues = { runs: [string, number][]; run: number | null; why: string; gone: number; at: string;
  rows: { key: number; at: number; computed: number | null; yours?: number | null; added?: boolean }[] };
/** One setting (api/inspector.py: entry). own: set here, rather than inherited or a new figure's. */
export type Setting = { id: string; label: string; help: string; value: unknown; placeholder: string; own: boolean;
  kind: "number" | "int" | "text" | "longtext" | "toggle" | "choice" | "multi" | "colour" | "field" | "size" | "cell";
  options?: [string, unknown][]; derivs?: [string, string][]; blank?: boolean; start?: number; end?: number; step?: number };
export type Group = { key: string; title: string; note?: string; list?: boolean; does?: Doing[]; values?: boolean; where: At; sections: { title: string; rows: Setting[] }[] };
export type Inspection = { rev: number; node: string; ladder: [string, string][]; tabs: [string, string][]; tool: string; scope: string;
  focus: string; fold: string | null; where: At; groups: Group[]; does?: Doing[];
  fill?: (Filling & { dims: [string, string][]; names: [string, string][]; times: Record<string, [string, number][]> }) | null; add?: [string, string][]; own_layers?: boolean; fields?: Field[] };
/** What the inspector is asked for: a node (figures/edit/nodes.py), its tab, and a part clicked or a setting to open. */
export type Place = { node: string; tool?: string; part?: string; row?: string; fold?: string | null };
/** Something being saved (api/exporting.py). exists: files it would replace, so it saved nothing yet. */
export type Job = { what: "image" | "animation" | "tables" | "template" | "runs"; running: boolean; text: string; files: string[]; notes: string[]; exists: string[]; error: string };
export type Finding = { text: string; label: string; node: string; tool: string; row: string; fold: string | null };
/** times: the first panel's in each frame of an animation of every output. video: why there can be no MP4. */
export type ExportOptions = { sections: { title: string; rows: Setting[] }[]; path: string; caption: string; times: Shot[]; most: number; video: string; tables: boolean; templates: string };
type Shot = [label: string, seconds: number];
/** The frames of an animation of every step-th output, until time end (s). */
export const framesOf = (times: Shot[], step: number, end = Infinity) => times.filter(([, t], i) => i % step === 0 && t <= end + 1);
export type Side = "left" | "right" | "above" | "below";
export type Axis = "widths" | "heights";
/** bar: a panel the selected colorbar serves. */
export type Selected = { panel: number | null; part?: string; bar?: number; /** An annotation's place in the list. */ mark?: number };

/** What can be drawn on a panel, and how: at a click, by dragging, by sketching, or point after point. */
export type Pen = { name: string; kind: string; front?: string; by: "click" | "drag" | "sketch" | "points" };
export const PENS: Pen[] = [
  ...[["Cold front", "cold"], ["Warm front", "warm"], ["Stationary front", "stationary"], ["Occluded front", "occluded"], ["Outflow boundary", "outflow"]]
    .map(([name, front]) => ({ name, front, kind: "front", by: "points" as const })),
  { name: "Curve", kind: "curve", by: "points" }, { name: "Freehand", kind: "curve", by: "sketch" }, { name: "Polygon", kind: "polygon", by: "points" },
  { name: "Text", kind: "text", by: "click" }, { name: "Arrow", kind: "arrow", by: "drag" }, { name: "Line", kind: "line", by: "drag" },
  { name: "Box", kind: "box", by: "drag" }, { name: "Ellipse", kind: "ellipse", by: "drag" }, { name: "Circle", kind: "circle", by: "drag" },
  { name: "Marker", kind: "marker", by: "click" }, { name: "Vertical line", kind: "vline", by: "click" }, { name: "Horizontal line", kind: "hline", by: "click" }];
export const PEN_HELP = { click: "Click where it goes.", drag: "Drag from one end or corner to the other (a circle: from its centre; an arrow: to its tip).",
  sketch: "Drag to sketch it.", points: "Click point after point; double-click or Enter finishes, Backspace takes the last one back." };

/** A line through points, as SVG: the curve matplotlib draws (draw/marks.py: ann_path), or straight. */
export function linePath(pts: Point[], smooth: boolean, closed = false) {
  let d = "M" + pts[0];
  for (let i = 1; i < pts.length; i++) {
    const a = pts[i - 2] ?? pts[i - 1], b = pts[i - 1], c = pts[i], e = pts[i + 1] ?? c;
    d += smooth && !closed ? `C${b.map((v, k) => v + (c[k] - a[k]) / 6)} ${c.map((v, k) => v - (e[k] - b[k]) / 6)} ${c}` : "L" + c;
  }
  return closed ? d + "Z" : d;
}
/** The middle of each stretch between points, on that line: [the point it comes before, where]. */
export function middles(pts: Point[], smooth: boolean, closed = false): [number, Point][] {
  return pts.map((c, i): [number, Point] | undefined => {
    if (!i && !closed) return;
    const b = pts[i - 1] ?? pts[pts.length - 1];
    if (!smooth || closed) return [i || pts.length, [(b[0] + c[0]) / 2, (b[1] + c[1]) / 2]];
    const a = pts[i - 2] ?? b, e = pts[i + 1] ?? c;
    return [i, [0, 1].map(k => (9 * (b[k] + c[k]) - a[k] - e[k]) / 16) as Point];
  }).filter(m => m !== undefined);
}
/** The points of a mark made of them, in order. */
export const pointsOf = (mark: Mark) => Object.keys(mark.grips).filter(g => g[0] === "p").map(g => mark.grips[g]);
/** Its points while grip `grip` is dragged from one point to another. */
export function reshaped(pts: Point[], grip: string, from: Point, to: Point): Point[] {
  const by = (p: Point): Point => [p[0] + to[0] - from[0], p[1] + to[1] - from[1]], n = Number(grip.slice(1));
  if (grip === "all") return pts.map(by);
  return grip[0] === "m" ? [...pts.slice(0, n), to, ...pts.slice(n)] : pts.map((p, i) => i === n ? by(p) : p);
}
/** A sketch with the points that matter: none left out is further than `near` from the line. */
export function simplified(pts: Point[], near: number): Point[] {
  if (pts.length < 3) return pts;
  const [a, b] = [pts[0], pts[pts.length - 1]], dx = b[0] - a[0], dy = b[1] - a[1], length = Math.hypot(dx, dy);
  const far = pts.map(p => length ? Math.abs((p[0] - a[0]) * dy - (p[1] - a[1]) * dx) / length : Math.hypot(p[0] - a[0], p[1] - a[1]));
  const at = far.indexOf(Math.max(...far));
  return far[at] <= near ? [a, b] : [...simplified(pts.slice(0, at + 1), near).slice(0, -1), ...simplified(pts.slice(at), near)];
}

/** What a new figure can start from: a letter for each cell, the same one where a panel spans. */
export const LAYOUTS: { name: string; rows: string[]; heights?: number[]; kinds: string[] }[] = [
  { name: "Mixed", rows: ["AB", "CC"], heights: [0.63, 0.37], kinds: ["plan", "plan", "line"] },
  { name: "2 × 2", rows: ["AB", "CD"], kinds: ["plan", "plan", "plan", "plan"] },
  { name: "Feature", rows: ["AAB", "AAC"], kinds: ["plan", "plan", "plan"] },
  { name: "Stacked", rows: ["AA", "BC"], heights: [0.33, 0.67], kinds: ["line", "plan", "plan"] },
  { name: "Triptych", rows: ["ABC"], kinds: ["plan", "plan", "plan"] },
  { name: "Single", rows: ["A"], kinds: ["plan"] }];
/** The cell each letter of a layout covers, A first. */
export function cellsOf(rows: string[]): Panel["cell"][] {
  return [...new Set(rows.join(""))].sort().map(letter => {
    const r = rows.findIndex(row => row.includes(letter)), c = rows[r].indexOf(letter);
    return [r, c, rows.filter(row => row.includes(letter)).length, rows[r].lastIndexOf(letter) - c + 1];
  });
}
/** A panel of a figure not made yet. They stay in reading order, as the service letters them. */
export type Planned = { cell: Panel["cell"]; kind: string };
export const MOST_LINES = 12; // (rows, or columns: figures/edit/docedit.py)
export const letterOf = (i: number): string => (i < 26 ? "" : letterOf(Math.floor(i / 26) - 1)) + String.fromCharCode(97 + i % 26);
const inOrder = (panels: Planned[]) => [...panels].sort((a, b) => a.cell[0] - b.cell[0] || a.cell[1] - b.cell[1]);
const spanOf = (cells: Panel["cell"][]): Panel["cell"] => {
  const r = Math.min(...cells.map(c => c[0])), c = Math.min(...cells.map(c => c[1]));
  return [r, c, Math.max(...cells.map(c => c[0] + c[2])) - r, Math.max(...cells.map(c => c[1] + c[3])) - c];
};
/** The panels of the smallest box around two cells that cuts through none. */
export function covered(panels: Planned[], from: Panel["cell"], to: Panel["cell"]): Planned[] {
  let box = spanOf([from, to]);
  for (;;) {
    const [r, c, h, w] = box, inside = panels.filter(({ cell: [y, x, a, b] }) => y < r + h && r < y + a && x < c + w && c < x + b);
    const next = spanOf([box, ...inside.map(p => p.cell)]);
    if (next.join() === box.join()) return inside;
    box = next;
  }
}
/** Those panels (covered's) as one, of the first one's kind. */
export const joined = (panels: Planned[], some: Planned[]) =>
  inOrder([...panels.filter(p => !some.includes(p)), { cell: spanOf(some.map(p => p.cell)), kind: some[0].kind }]);
/** Those panels with one for each cell. */
export const separated = (panels: Planned[], some: Planned[]) => inOrder(panels.flatMap(p => !some.includes(p) ? [p]
  : Array.from({ length: p.cell[2] * p.cell[3] }, (_, i): Planned => ({ ...p, cell: [p.cell[0] + Math.floor(i / p.cell[3]), p.cell[1] + i % p.cell[3], 1, 1] }))));
/** The panels on a grid of another size: cut to it, with maps in what is new. */
export function regrid(panels: Planned[], rows: number, cols: number): Planned[] {
  const kept = panels.filter(({ cell: [r, c] }) => r < rows && c < cols).map(({ cell: [r, c, h, w], kind }): Planned =>
    ({ kind, cell: [r, c, Math.min(h, rows - r), Math.min(w, cols - c)] }));
  const fresh = Array.from({ length: rows * cols }, (_, i): Planned => ({ kind: "plan", cell: [Math.floor(i / cols), i % cols, 1, 1] }))
    .filter(p => !covered(kept, p.cell, p.cell).length);
  return inOrder([...kept, ...fresh]);
}
/** The cells no panel covers, where the picture has them. */
export const freeCells = (figure: Figure, picture: Picture) => picture.cells.filter(([r, c]) =>
  !figure.panels.some(({ cell: [y, x, h, w] }) => y <= r && r < y + h && x <= c && c < x + w));
/** The sides of a panel with something of the grid beside it. */
export function sidesOf(figure: Figure, { cell: [r, c, h, w] }: Panel): Side[] {
  const rows = figure.grid?.heights.length ?? 1, cols = figure.grid?.widths.length ?? 1;
  return [...c > 0 ? ["left" as const] : [], ...c + w < cols ? ["right" as const] : [],
    ...r > 0 ? ["above" as const] : [], ...r + h < rows ? ["below" as const] : []];
}
/** The box between two points, kept inside another. */
export function boxOf([l, r, t, b]: Box, from: Point, to: Point): Box {
  const x = [from[0], to[0]].map(v => Math.min(r, Math.max(l, v))).sort((a, b) => a - b);
  const y = [from[1], to[1]].map(v => Math.min(b, Math.max(t, v))).sort((a, b) => a - b);
  return [x[0], x[1], y[0], y[1]];
}

export const PART_NAMES: Record<string, string> = { title: "title", xlabel: "x label", ylabel: "y label", rowlabel: "row label",
  letters: "panel letter", time_label: "time label", run_label: "run name", z_label: "height label", legend: "legend",
  "own legend": "legend", "figure legend": "figure legend", suptitle: "figure title", colorbar: "colorbar", "own colorbar": "own colorbar" };

export async function decodePicture(response: Response): Promise<Picture> {
  const bytes = await response.arrayBuffer();
  const start = 4 + new DataView(bytes).getUint32(0, true);
  const head = JSON.parse(new TextDecoder().decode(new Uint8Array(bytes, 4, start - 4)));
  return { ...head, url: URL.createObjectURL(new Blob([new Uint8Array(bytes, start)], { type: "image/png" })) };
}

export const within = ([l, r, t, b]: Box, [x, y]: Point) => l <= x && x <= r && t <= y && y <= b;

/** What a press is on: a part (title, legend, colorbar...), else an inset or panel, else the figure. */
export function hit(picture: Picture, at: Point): Selected {
  const part = picture.parts.find(p => within(p.box, at));
  if (part?.part === "colorbar") return { panel: null, part: part.part, bar: part.panels[0] };
  if (part) return { panel: part.panel, part: part.part };
  return { panel: picture.boxes.find(([, box]) => within(box, at))?.[0] ?? null };
}

/** What a press on an end of an axis or colorbar selects. */
export const ownerOf = (picture: Picture, { axis, panel }: AxisEnd): Selected => axis !== "bar" ? { panel }
  : picture.parts.some(p => p.part === "colorbar" && p.panels[0] === panel) ? { panel: null, part: "colorbar", bar: panel }
    : { panel, part: "own colorbar" };
/** The ends of an axis as a range, low to high, and which of the two this one is. */
export const rangeOf = ({ values: [a, b], end }: AxisEnd): { bounds: [number, number]; at: 0 | 1 } => {
  const short = (v: number) => +v.toPrecision(6);
  return a < b ? { bounds: [short(a), short(b)], at: end } : { bounds: [short(b), short(a)], at: end ? 0 : 1 };
};

/** Where the settings of what is selected are. An inset is drawn under its negative id. */
export function placeOf(figure: Figure, { panel, part, bar, mark }: Selected, tool?: string): Place {
  if (mark !== undefined) return { node: panel === null ? "figure" : "panel:" + panel, tool: "marks", fold: "ann:" + mark };
  if (bar !== undefined) return { node: "bar:" + bar, tool };
  if (panel === null) return { node: "figure", tool, part };
  if (panel >= 0) return { node: "panel:" + panel, tool, part };
  const host = figure.panels.find(p => p.insets.includes(-panel));
  return host ? { node: `inset:${host.id}:${-panel}`, tool } : { node: "figure", tool };
}
/** What a node outlines in the picture (undefined: what is outlined now stays). */
export function selectedAt(node: string): Selected | undefined {
  const [kind, pid, iid] = node.split(":");
  if (kind === "panel" || kind === "layer") return { panel: Number(pid) };
  if (kind === "inset") return { panel: -Number(iid) };
  if (kind === "bar") return { panel: null, part: "colorbar", bar: Number(pid) };
  if (kind === "figure") return { panel: null };
}

export type Snap = { location: string; box: Box };
/** The corner of `box` a legend or an inset dropped at a point goes to. */
export function corner([l, r, t, b]: Box, [x, y]: Point): Snap {
  const cx = (l + r) / 2, cy = (t + b) / 2, up = y < cy, left = x < cx;
  return { location: (up ? "upper" : "lower") + (left ? " left" : " right"),
    box: [left ? l : cx, left ? cx : r, up ? t : cy, up ? cy : b] };
}
/** The side of `box` a colorbar dropped at a point goes to. */
export function side([l, r, t, b]: Box, [x, y]: Point): Snap {
  const w = (r - l) * 0.12, h = (b - t) * 0.12;
  const sides: [number, Snap][] = [
    [x - l, { location: "left", box: [l, l + w, t, b] }], [r - x, { location: "right", box: [r - w, r, t, b] }],
    [y - t, { location: "top", box: [l, r, t, t + h] }], [b - y, { location: "bottom", box: [l, r, b - h, b] }]];
  return sides.reduce((a, c) => c[0] < a[0] ? c : a)[1];
}
export const around = (boxes: Box[]): Box => [Math.min(...boxes.map(b => b[0])), Math.max(...boxes.map(b => b[1])),
  Math.min(...boxes.map(b => b[2])), Math.max(...boxes.map(b => b[3]))];

/** Where a dragged panel would land: a free cell, or a panel of the same shape to swap with. */
export function dropCell(figure: Figure, picture: Picture, panel: Panel, at: Point) {
  const found = picture.cells.find(([, , box]) => within(box, at));
  if (!found) return;
  const [row, col, box] = found;
  const other = figure.panels.find(p => p.cell[0] === row && p.cell[1] === col);
  if (other?.id === panel.id) return;
  return { row, col, box, other: other?.id,
    ok: !other || (other.cell[2] === panel.cell[2] && other.cell[3] === panel.cell[3]) };
}

export type Divider = Pick<Bar, "dir" | "at" | "from" | "to" | "size" | "span"> & { key: Axis; index: number };
/** The lines between columns and between rows, where panels on both sides meet (SplitTree's bars:
 * percent of the picture). size: the first one's share of the pair. */
export function dividers(figure: Figure, picture: Picture): Divider[] {
  const boxes = new Map(picture.boxes), out: Divider[] = [];
  for (const key of ["widths", "heights"] as const) {
    const c = key === "widths" ? 1 : 0, [lo, hi, from, to] = c ? [0, 1, 2, 3] : [2, 3, 0, 1];
    const shares = figure.grid?.[key] ?? [];
    const drawn = figure.panels.flatMap(p => { const box = boxes.get(p.id); return box ? [{ box, start: p.cell[c], end: p.cell[c] + p.cell[c + 2] }] : []; });
    // (axes kept at equal scale are smaller than their cell: the largest is nearest to it)
    const unit = Math.max(0, ...drawn.map(p => (p.box[hi] - p.box[lo]) / shares.slice(p.start, p.end).reduce((a, b) => a + b, 0)));
    for (let i = 0; i + 1 < shares.length; i++) {
      const before = drawn.filter(p => p.end === i + 1), after = drawn.filter(p => p.start === i + 1);
      if (!before.length || !after.length) continue;
      const both = around([...before, ...after].map(p => p.box)), pair = shares[i] + shares[i + 1];
      out.push({ key, index: i, dir: c ? "row" : "column", size: 100 * shares[i] / pair, span: 100 * unit * pair,
        at: 50 * (Math.max(...before.map(p => p.box[hi])) + Math.min(...after.map(p => p.box[lo]))),
        from: 100 * both[from], to: 100 * both[to] });
    }
  }
  return out;
}

/** The shares with the pair either side of divider `index` split at `size` percent. */
export function resized(shares: number[], index: number, size: number) {
  const pair = shares[index] + shares[index + 1], first = +(pair * size / 100).toFixed(3);
  return shares.map((v, i) => i === index ? first : i === index + 1 ? +(pair - first).toFixed(3) : v);
}

/** What was typed over a point: a number, null (left out), "" (as computed), or undefined (neither). */
export function typedValue(text: string): number | null | "" | undefined {
  const s = text.trim().toLowerCase();
  if (!s) return "";
  if (["blank", "nan", "none", "-", "–"].includes(s)) return null;
  const v = Number(s);
  return Number.isFinite(v) ? v : undefined;
}
/** How the picture looks to eyes without one kind of cone, or in grey: 2.x's matrices (figures/shell/vision.py), for linear RGB. */
export const VISION: Record<string, number[]> = {
  "Greyscale": [0.2126, 0.7152, 0.0722, 0.2126, 0.7152, 0.0722, 0.2126, 0.7152, 0.0722],
  "No red cones (protanopia)": [0.152286, 1.052583, -0.204868, 0.114503, 0.786281, 0.099216, -0.003882, -0.048116, 1.051998],
  "No green cones (deuteranopia)": [0.367322, 0.860646, -0.227968, 0.280085, 0.672501, 0.047413, -0.011820, 0.042940, 0.968881],
  "No blue cones (tritanopia)": [1.255528, -0.076749, -0.178779, -0.078411, 0.930809, 0.147602, 0.004733, 0.691367, 0.303900] };
/** A 3 × 3 matrix as an SVG feColorMatrix takes it. */
export const colorMatrix = (m: number[]) => [0, 3, 6].map(i => [...m.slice(i, i + 3), 0, 0].join(" ")).join(" ") + " 0 0 0 1 0";
