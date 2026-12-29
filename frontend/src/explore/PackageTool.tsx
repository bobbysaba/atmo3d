// A data type's own tool or data source, drawn from the blocks it describes (core/tools.py).
import { useEffect, useRef, useState } from "react";

type Value = string | number | boolean | null;
type Values = Record<string, Value>;
type Input = { key: string; label: string; value: Value; kind: "number" | "text" | "date" | "choice"; min?: number; max?: number; step?: number; choices?: [string, string][] };
type Plot = { x: string; y: string; line: [(number | null)[], number[]]; points: [(number | null)[], number[], string[]] };
export type Block = { text: string; tone?: string } | { title: string; rows: [string, string][] }
  | { columns: string[]; table: (string | number | null)[][]; picked?: number | null; levels?: number[] }
  | Plot | { hodograph: [number[], number[], number[]] } | { form: Input[]; actions: [string, string][] };
type Result = { message?: string; open?: string; follow?: boolean; next?: Values; done?: number; total?: number };
/** What a tool is shown for: the run and the selected map's time, fill and clicked point. */
export type ToolView = { source: string; t: number; field: string; level: number | string; x?: number; y?: number };
export type PackageToolInfo = { key: string; label: string; icon: string; click: string };
export type SourceInfo = { key: string; label: string; tip: string };

async function post(url: string, body: object, signal: AbortSignal) {
  const r = await fetch(url, { method: "POST", signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw Error(typeof data.detail === "string" ? data.detail : r.statusText);
  return data;
}

/** Press an action, then each step it asks for (`next`), until it is done or cancelled. */
export async function act(send: (values: Values) => Promise<Result>, values: Values, step: (r: Result) => void) {
  let result = await send(values);
  step(result);
  while (result.next) {
    result = await send({ ...values, ...result.next });
    step(result);
  }
  return result;
}

/** SVG path of a line, broken at missing values. */
export function linePath(xs: (number | null)[], ys: number[], x: (v: number) => number, y: (v: number) => number) {
  let pen = "M";
  return xs.map((v, i) => {
    if (v === null) { pen = "M"; return ""; }
    const d = pen + x(v).toFixed(1) + " " + y(ys[i]).toFixed(1);
    pen = "L";
    return d;
  }).join("");
}

function Profile({ x: xLabel, y: yLabel, line, points }: Plot) {
  const xs = [...line[0], ...points[0]].filter(v => v !== null), ys = [...line[1], ...points[1]];
  if (!xs.length) return <small>No values in this column.</small>;
  const lo = Math.min(...xs), hi = Math.max(...xs), top = Math.max(...ys);
  const x = (v: number) => 44 + 240 * (hi > lo ? (v - lo) / (hi - lo) : 0.5), y = (v: number) => 210 - 200 * (top ? v / top : 0);
  return <svg viewBox="0 0 300 246" role="img" aria-label={xLabel + " against " + yLabel} fontSize="11" fill="currentColor">
    <path d="M44 10V210H284" fill="none" stroke="var(--line)" />
    <path d={linePath(...line, x, y)} fill="none" stroke="#38bdf8" strokeWidth="2" />
    {points[0].map((v, i) => v !== null && <circle key={i} cx={x(v)} cy={y(points[1][i])} r="3.5" fill="#fbbf24">
      <title>{`${points[2][i]}: ${v.toPrecision(4)} at ${points[1][i].toFixed(2)} km`}</title></circle>)}
    <text x="40" y="14" textAnchor="end">{top.toFixed(1)}</text><text x="40" y="210" textAnchor="end">0</text>
    <text x="44" y="224">{lo.toPrecision(3)}</text><text x="284" y="224" textAnchor="end">{hi.toPrecision(3)}</text>
    <text x="164" y="240" textAnchor="middle">{xLabel}</text>
    <text transform="translate(12 110) rotate(-90)" textAnchor="middle">{yLabel}</text>
  </svg>;
}

const LAYERS = [[3, "#ef4444"], [6, "#22c55e"], [9, "#fbbf24"], [Infinity, "#38bdf8"]] as const; // (km: a hodograph's usual colors)

/** Winds (u, v m/s) by height z (km), joined in order, with a ring every 10 m/s (20 for strong winds). */
export function Hodograph({ hodograph: [us, vs, zs] }: { hodograph: [number[], number[], number[]] }) {
  const most = Math.max(10, ...us.map((u, i) => Math.hypot(u, vs[i]))), every = most > 50 ? 20 : 10;
  const rings = Array.from({ length: Math.ceil(most / every) }, (_, i) => (i + 1) * every);
  const k = 130 / rings[rings.length - 1], x = (u: number) => 150 + k * u, y = (v: number) => 140 - k * v;
  const color = (z: number) => LAYERS.find(([top]) => z <= top)![1];
  return <svg viewBox="0 0 300 296" role="img" aria-label="Hodograph" fontSize="11" fill="currentColor">
    <path d="M20 140H280M150 10V270" stroke="var(--line)" />
    {rings.map(r => <g key={r}><circle cx="150" cy="140" r={k * r} fill="none" stroke="var(--line)" /><text x={152 + k * r} y="138" textAnchor="end">{r}</text></g>)}
    {us.slice(1).map((u, i) => <path key={i} d={`M${x(us[i])} ${y(vs[i])}L${x(u)} ${y(vs[i + 1])}`} stroke={color(zs[i + 1])} strokeWidth="2" />)}
    {us.map((u, i) => <circle key={i} cx={x(u)} cy={y(vs[i])} r="3" fill={color(zs[i])}><title>{`${zs[i].toFixed(1)} km: u ${u.toFixed(1)}, v ${vs[i].toFixed(1)} m/s`}</title></circle>)}
    <text x="150" y="290" textAnchor="middle">u, v (m/s) · <tspan fill={LAYERS[0][1]}>0–3</tspan> <tspan fill={LAYERS[1][1]}>3–6</tspan> <tspan fill={LAYERS[2][1]}>6–9</tspan> <tspan fill={LAYERS[3][1]}>9+ km</tspan></text>
  </svg>;
}

/** view: the open run's tool; absent: a source of the dataset browser. pick(level) puts the
 * map's fill on a level; open(path, follow) opens the run an action made. */
export function PackageTool({ tool, view, pick, open }: {
  tool: { key: string; label: string }; view?: ToolView; pick?: (level: number) => void;
  open: (path: string, follow: boolean) => Promise<void>;
}) {
  const [blocks, setBlocks] = useState<Block[]>();
  const [draft, setDraft] = useState<Values>({});
  const [error, setError] = useState("");
  const [state, setState] = useState<Result>({});
  const [busy, setBusy] = useState(false);
  const [asked, again] = useState(0);
  const job = useRef<AbortController>(undefined);
  const url = view ? "api/tool" : "api/source";
  const ask = JSON.stringify({ key: tool.key, ...view, values: draft });
  useEffect(() => () => job.current?.abort(), []);
  useEffect(() => {
    const ctrl = new AbortController();
    const wait = setTimeout(() => post(url, JSON.parse(ask), ctrl.signal).then(r => { setBlocks(r.blocks); setError(""); })
      .catch(e => { if (!ctrl.signal.aborted) setError(String(e)); }), 200);
    return () => { clearTimeout(wait); ctrl.abort(); };
  }, [url, ask, asked]);
  // What each input holds: the draft, else what the tool shows.
  const values = () => ({ ...Object.fromEntries((blocks ?? []).flatMap(b => "form" in b ? b.form.map(i => [i.key, i.value]) : [])), ...draft });
  async function press(action: string) {
    const ctrl = job.current = new AbortController();
    setBusy(true); setError(""); setState({});
    try {
      const result = await act(v => post(url, { key: tool.key, ...view, action, values: v }, ctrl.signal), values(), setState);
      if (result.open) await open(result.open, !!result.follow);
      again(n => n + 1);
    } catch (e) {
      if (ctrl.signal.aborted) setState({ message: "Stopped." });
      else setError(String(e));
    } finally { setBusy(false); }
  }
  return <div className="package-tool">
    {!blocks && !error && <small role="status">Reading…</small>}
    {blocks?.map((b, i) => "form" in b ? <form key={i} onSubmit={e => { e.preventDefault(); if (b.actions.length) void press(b.actions[0][0]); }}>
      {b.form.map(f => { const value = draft[f.key] !== undefined ? draft[f.key] : f.value;
        const set = (v: Value) => setDraft(d => ({ ...d, [f.key]: v }));
        return <label key={f.key}>{f.label}{f.kind === "choice" ?
          <select disabled={busy} value={String(value)} onChange={e => set(e.target.value)}>{f.choices?.map(([v, label]) => <option key={v} value={v}>{label}</option>)}</select> :
          <input disabled={busy} type={f.kind} value={value === null ? "" : String(value)} min={f.min} max={f.max} step={f.kind === "number" ? "any" : undefined}
            onChange={e => set(f.kind !== "number" ? e.target.value : e.target.value === "" ? null : Number(e.target.value))} />}</label>; })}
      <div className="actions">{b.actions.map(([action, label], j) => <button key={action} type={j ? "button" : "submit"} disabled={busy}
        onClick={j ? () => void press(action) : undefined}>{label}</button>)}</div>
    </form> : "table" in b ? <table key={i}><thead><tr>{b.columns.map(c => <th key={c}>{c}</th>)}</tr></thead>
      <tbody>{b.table.map((row, j) => <tr key={j} aria-selected={b.picked === b.levels?.[j]}>{row.map((v, c) => <td key={c}>
        {!c && b.levels && pick ? <button aria-pressed={b.picked === b.levels[j]} title="Show on the map" onClick={() => pick(b.levels![j])}>{v}</button> : v ?? "–"}</td>)}</tr>)}</tbody></table> :
      "rows" in b ? <div key={i}><strong>{b.title}</strong><table><tbody>{b.rows.map(([name, v]) => <tr key={name}><th>{name}</th><td>{v}</td></tr>)}</tbody></table></div> :
      "hodograph" in b ? <Hodograph key={i} {...b} /> : "line" in b ? <Profile key={i} {...b} /> : <p key={i} className={b.tone}>{b.text}</p>)}
    {busy && <div role="status">{state.total ? <progress value={state.done} max={state.total} /> : "Working…"} <button onClick={() => job.current?.abort()}>Cancel</button></div>}
    {state.message && <p role="status">{state.message}{state.next && ` (${state.done} of ${state.total})`}</p>}
    {error && <p role="alert">{error} <button onClick={() => again(n => n + 1)}>Retry</button></p>}
  </div>;
}
