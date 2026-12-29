/** Nested splits (Stage 3): the arrangement of views as a tree of rows and columns.
 * Leaves are stable view ids (as workspace.ts ids), so a view keeps its science whatever its
 * place. Sizes are percentages of the parent; every divider resizes its two neighbours only. */
export type Leaf = { id: string };
export type Branch = { dir: "row" | "column"; sizes: number[]; children: LayoutNode[] };
export type LayoutNode = Leaf | Branch;
export type Side = "left" | "right" | "top" | "bottom";

export const MIN_SHARE = 10; // (percent of the parent; keeps every header reachable)
export const isLeaf = (n: LayoutNode): n is Leaf => "id" in n;

export function leaves(n: LayoutNode): string[] {
  return isLeaf(n) ? [n.id] : n.children.flatMap(leaves);
}

const even = (k: number) => Array.from({ length: k }, () => 100 / k);
function normal(sizes: number[]) {
  const sum = sizes.reduce((a, b) => a + b, 0) || 1;
  return sizes.map(s => (100 * s) / sum);
}
function branch(dir: Branch["dir"], children: LayoutNode[], sizes = even(children.length)): LayoutNode {
  const flat: LayoutNode[] = [], flatSizes: number[] = [];
  children.forEach((c, i) => {
    if (!isLeaf(c) && c.dir === dir) c.children.forEach((g, j) => { flat.push(g); flatSizes.push(sizes[i] * c.sizes[j] / 100); });
    else { flat.push(c); flatSizes.push(sizes[i]); }
  });
  return flat.length === 1 ? flat[0] : { dir, sizes: normal(flatSizes), children: flat };
}

/** The existing grid layout (workspace.ts: order, dir, col = right share, row = lower share). */
export function fromGrid(order: string[], dir: Branch["dir"], col: number, row: number): LayoutNode {
  const [a, b, c, d] = order.map(id => ({ id }));
  if (order.length <= 1) return a ?? { dir: "row", sizes: [], children: [] };
  if (order.length === 2) return branch(dir, [a, b], dir === "row" ? [100 - col, col] : [100 - row, row]);
  const top = branch("row", [a, b], [100 - col, col]);
  const bottom = d ? branch("row", [c, d], [100 - col, col]) : c;
  return branch("column", [top, bottom], [100 - row, row]);
}

/** Put newId beside id (after it, or before for left/top); a same-direction parent gains a child. */
export function split(n: LayoutNode, id: string, newId: string, side: Side = "right"): LayoutNode {
  const dir = side === "left" || side === "right" ? "row" : "column", before = side === "left" || side === "top";
  const visit = (node: LayoutNode): LayoutNode => {
    if (isLeaf(node)) return node.id === id ? branch(dir, before ? [{ id: newId }, node] : [node, { id: newId }]) : node;
    const i = node.children.findIndex(c => isLeaf(c) && c.id === id);
    if (i >= 0 && node.dir === dir) {
      const children = [...node.children], sizes = [...node.sizes], half = sizes[i] / 2;
      children.splice(before ? i : i + 1, 0, { id: newId });
      sizes.splice(i, 1, half, half);
      return { ...node, children, sizes };
    }
    return { ...node, children: node.children.map(visit) };
  };
  return visit(n);
}

/** Without view id: its share goes to its neighbours; one-child branches collapse. */
export function remove(n: LayoutNode, id: string): LayoutNode | null {
  if (isLeaf(n)) return n.id === id ? null : n;
  const kept = n.children.map((c, i) => [remove(c, id), n.sizes[i]] as const).filter(([c]) => c) as [LayoutNode, number][];
  if (!kept.length) return null;
  return branch(n.dir, kept.map(([c]) => c), normal(kept.map(([, s]) => s)));
}

export function swap(n: LayoutNode, a: string, b: string): LayoutNode {
  if (isLeaf(n)) return n.id === a ? { id: b } : n.id === b ? { id: a } : n;
  return { ...n, children: n.children.map(c => swap(c, a, b)) };
}

/** Move view id beside target (a drag onto target's edge); its old share goes to its neighbours. */
export function move(n: LayoutNode, id: string, target: string, side: Side): LayoutNode {
  const rest = id === target ? null : remove(n, id);
  return rest && leaves(rest).includes(target) ? split(rest, target, id, side) : n;
}

/** Resize the divider after child `index` of the branch at `path` (child indices from the root). */
export function resize(n: LayoutNode, path: number[], index: number, delta: number, min = MIN_SHARE): LayoutNode {
  if (isLeaf(n)) return n;
  if (path.length) {
    const [head, ...rest] = path;
    return { ...n, children: n.children.map((c, i) => i === head ? resize(c, rest, index, delta, min) : c) };
  }
  const sizes = [...n.sizes], pair = sizes[index] + sizes[index + 1];
  if (sizes[index + 1] === undefined) return n;
  const left = Math.min(pair - min, Math.max(min, sizes[index] + delta));
  sizes[index] = left; sizes[index + 1] = pair - left;
  return { ...n, sizes };
}

/** Equal shares at every level (double-click a divider: reset its branch only via resetAt). */
export function resetAt(n: LayoutNode, path: number[]): LayoutNode {
  if (isLeaf(n)) return n;
  if (!path.length) return { ...n, sizes: even(n.children.length) };
  const [head, ...rest] = path;
  return { ...n, children: n.children.map((c, i) => i === head ? resetAt(c, rest) : c) };
}

/** A saved tree checked against the view ids that exist now: exact, each once. */
export function validTree(t: unknown, ids: string[]): t is LayoutNode {
  const seen: string[] = [];
  const ok = (n: unknown, depth: number): boolean => {
    if (!n || typeof n !== "object" || depth > 8) return false;
    const x = n as Partial<Branch> & { id?: unknown };
    if ("id" in x) { seen.push(String(x.id)); return typeof x.id === "string"; }
    return (x.dir === "row" || x.dir === "column") && Array.isArray(x.children) && x.children.length >= 2 &&
      Array.isArray(x.sizes) && x.sizes.length === x.children.length &&
      x.sizes.every((s: number) => Number.isFinite(s) && s >= MIN_SHARE - 1e-6) &&
      Math.abs(x.sizes.reduce((a: number, b: number) => a + b, 0) - 100) < 0.01 && x.children.every(c => ok(c, depth + 1));
  };
  return ok(t, 0) && seen.length === ids.length && new Set(seen).size === seen.length && seen.every(id => ids.includes(id));
}

export type Rect = { x: number; y: number; w: number; h: number }; // (percent of the container)
export type Bar = { path: number[]; index: number; dir: Branch["dir"]; at: number; from: number; to: number;
  size: number; span: number; between: [string[], string[]] };

/** Each view's rectangle and each divider's place, so views stay flat siblings in the page
 * (a split never re-parents a map's canvas) while the arrangement nests. */
export function place(n: LayoutNode, r: Rect = { x: 0, y: 0, w: 100, h: 100 }, path: number[] = [],
  out: { rects: Record<string, Rect>; bars: Bar[] } = { rects: {}, bars: [] }) {
  if (isLeaf(n)) { out.rects[n.id] = r; return out; }
  let offset = 0;
  n.children.forEach((c, i) => {
    const share = n.sizes[i] / 100;
    const child = n.dir === "row" ? { ...r, x: r.x + r.w * offset, w: r.w * share } : { ...r, y: r.y + r.h * offset, h: r.h * share };
    place(c, child, [...path, i], out);
    offset += share;
    if (i < n.children.length - 1) out.bars.push({ path, index: i, dir: n.dir, size: n.sizes[i],
      at: n.dir === "row" ? r.x + r.w * offset : r.y + r.h * offset,
      from: n.dir === "row" ? r.y : r.x, to: n.dir === "row" ? r.y + r.h : r.x + r.w,
      span: n.dir === "row" ? r.w : r.h, between: [leaves(c), leaves(n.children[i + 1])] });
  });
  return out;
}

/** A view's CSS box: its rectangle less half a gap on each inner edge (0: neighbours share their 1px borders). */
export function paneStyle(r: Rect, gap = 0) {
  const g = gap / 2, l = r.x > 0.01 ? g : 0, t = r.y > 0.01 ? g : 0;
  const rr = r.x + r.w < 99.99 ? g : 0, b = r.y + r.h < 99.99 ? g : 0;
  return { position: "absolute" as const, left: `calc(${r.x}% + ${l}px)`, top: `calc(${r.y}% + ${t}px)`,
    width: `calc(${r.w}% - ${l + rr}px)`, height: `calc(${r.h}% - ${t + b}px)` };
}
