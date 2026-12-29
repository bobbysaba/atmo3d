// The Figures Studio's settings at what is selected. Which there are, their choices and what they
// inherit all come from the service (api/inspector.py); here is one control for each kind of value.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { FIELDS_EVENT, FieldPicker } from "../shared/FieldPicker";
import { typedValue } from "./studio";
import type { At, Doing, Edit, Filling, Group, Inspection, LineValues, Place, Setting } from "./studio";

type Save = (value: unknown) => Promise<boolean>;
type Found = { label: string; section: string; place: string; row: string; node: string; tool: string; fold: string | null };
type Get = <T>(url: string, signal?: AbortSignal) => Promise<T>;
const query = (at: Record<string, unknown>) => new URLSearchParams(
  Object.entries(at).filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => [k, String(v)]));

export default function StudioInspector({ rev, place, go, edit, get, top }: {
  /** What goes above the settings (a selected mark's own bar). */ top?: ReactNode;
  rev: number; place: Place; go: (place: Place) => void; edit: (e: Edit) => Promise<boolean>; get: Get;
}) {
  const [data, setData] = useState<Inspection & { of: Place }>(); // (of: the place it answers)
  const [error, setError] = useState("");
  const [fields, refresh] = useState(0); // (a field of yours was saved: the lists again)
  const [folds, setFolds] = useState<Record<string, boolean>>({});
  const body = useRef<HTMLDivElement>(null), opened = useRef<Place>(undefined);
  useEffect(() => {
    const again = () => refresh(n => n + 1);
    window.addEventListener(FIELDS_EVENT, again);
    return () => window.removeEventListener(FIELDS_EVENT, again);
  }, []);
  useEffect(() => {
    const stop = new AbortController();
    get<Inspection>("inspect?" + query({ rev, node: place.node, tool: place.tool, part: place.part, row: place.row }), stop.signal)
      .then(next => { if (!stop.signal.aborted) { setData({ ...next, of: place }); setError(""); } })
      .catch(e => { if (!stop.signal.aborted) setError((e as Error).message); });
    return () => stop.abort();
  }, [rev, place, get, fields]);

  const fold = place.fold ?? data?.fold;
  /** Open unless closed by hand: the only group, the one asked for, the first section, the one asked for. */
  const isOpen = (key: string, otherwise: boolean) => folds[key] ?? otherwise;
  const toggle = (key: string, open: boolean) => setFolds(f => f[key] === open ? f : { ...f, [key]: open });
  const holds = (g: Group, title?: string) => !!data?.focus && (!fold || g.key === fold || g.key.endsWith("/" + fold)) &&
    g.sections.some(s => (title === undefined || s.title === title) && s.rows.some(r => r.id === data.focus));
  useEffect(() => { // (once for each place gone to: an edit there must not move the list again)
    if (!data || data.of !== place || opened.current === place) return;
    if (!data.focus && place.fold) { // (one of a list: a mark selected in the picture)
      opened.current = place;
      setFolds(f => ({ ...f, [place.fold!]: true }));
      requestAnimationFrame(() => body.current?.querySelector(`[data-group="${CSS.escape(place.fold!)}"]`)?.scrollIntoView({ block: "nearest" }));
      return;
    }
    if (!data.focus) return;
    opened.current = place;
    const g = data.groups.find(g => holds(g)), s = g?.sections.find(s => s.rows.some(r => r.id === data.focus));
    if (!g || !s) return;
    setFolds(f => ({ ...f, [g.key]: true, [g.key + "/" + s.title]: true }));
    requestAnimationFrame(() => {
      const row = body.current?.querySelector<HTMLElement>(`[data-group="${CSS.escape(g.key)}"] [data-row="${CSS.escape(data.focus)}"]`);
      row?.scrollIntoView({ block: "center" });
      if (place.row) row?.querySelector<HTMLElement>("input,select,textarea,button")?.focus({ preventScroll: true }); // (not after a click: a title may be being typed)
    });
  }, [data, place]);

  if (!data) return <aside className="studio-inspector" aria-label="Settings">{error || "Reading the settings…"}</aside>;
  const bar = data.node.startsWith("bar:"), only = data.groups.length === 1;
  return <aside className="studio-inspector" aria-label="Settings">
    {top}
    <Find rev={rev} node={data.node} go={go} get={get} />
    <div className="levels" role="group" aria-label="What an edit reaches">
      {data.ladder.map(([label, node]) => <button key={node} aria-pressed={node === data.node} onClick={() => go({ node, tool: data.tool || place.tool })}>{label}</button>)}
    </div>
    <p className="reach">{data.scope}.</p>
    {!!data.tabs.length && <div className="tabs" role="group" aria-label="Settings shown">
      {data.tabs.map(([key, label]) => <button key={key} aria-pressed={key === data.tool} onClick={() => go({ node: data.node, tool: key })}>{label}</button>)}
    </div>}
    {error && <p role="alert">{error}</p>}
    <div ref={body}>
      {!!data.does?.length && <Does does={data.does} edit={edit} />}
      {!!data.add?.length && <select aria-label="Add a layer" className="add" value="" onChange={e => void edit({ action: "layers", at: { ...data.where, layer: null }, how: "add", type: e.target.value })}>
        <option value="" disabled hidden>+ Add…</option>
        {data.add.map(([label, type]) => <option key={type} value={type}>{label}</option>)}
      </select>}
      {data.own_layers !== undefined && <label className="own-layers"><input type="checkbox" checked={data.own_layers} onChange={e => void edit({ action: "inset_do",
        panel: data.where.pid!, inset: data.where.iid!, how: e.target.checked ? "own" : "shared" })} />Layers of its own, starting as its panel's</label>}
      {data.groups.map((g, n) => {
        const parts = <>
          {g.list && <Actions at={g.where} edit={edit} />}
          {!!g.does?.length && <Does does={g.does} edit={edit} />}
          {g.note && <p className="reach">{g.note}</p>}
          {g.sections.map((s, i) => <Fold key={s.title} title={s.title} own={s.rows.filter(r => r.own).length}
            open={isOpen(g.key + "/" + s.title, bar || i === 0 || holds(g, s.title))} toggle={open => toggle(g.key + "/" + s.title, open)}>
            {s.rows.map(r => <Row key={r.id} row={r} fields={data.fields} focus={r.id === data.focus && holds(g)}
              save={value => edit({ action: "set", at: g.where, row: r.id, value })} back={() => void edit({ action: "back", at: g.where, rows: [r.id] })} />)}
            {s.rows.some(r => r.own) && <button className="reset" onClick={() => void edit({ action: "back", at: g.where, rows: s.rows.map(r => r.id) })}>↺ Reset {s.title.toLowerCase()}</button>}
          </Fold>)}
          {g.values && <Fold title="Values (change points)" own={0} open={isOpen(g.key + "/values", false)} toggle={open => toggle(g.key + "/values", open)}>
            <Values rev={rev} at={g.where} edit={edit} get={get} /></Fold>}
        </>;
        return <div key={g.key} className="group" data-group={g.key}>{g.title
          ? <Fold title={g.title} own={g.sections.reduce((k, s) => k + s.rows.filter(r => r.own).length, 0)}
            open={isOpen(g.key, only || (bar ? n < 2 : data.tool === "times") || holds(g))} toggle={open => toggle(g.key, open)}>{parts}</Fold>
          : parts}</div>;
      })}
      {data.fill && <Fold title="Fill the grid with maps" own={0} open={isOpen("fill", false)} toggle={open => toggle("fill", open)}>
        <Fill key={rev} start={data.fill} fields={data.fields ?? []} edit={edit} /></Fold>}
      {!data.groups.length && <p className="reach">Nothing to set here yet.</p>}
    </div>
  </aside>;
}

function Fold({ title, own, open, toggle, children }: { title: string; own: number; open: boolean; toggle: (open: boolean) => void; children: React.ReactNode }) {
  return <details open={open} onToggle={e => { e.stopPropagation(); toggle(e.currentTarget.open); }}>
    <summary>{title}{own > 0 && <small> · {own} changed</small>}</summary>{open && children}</details>;
}

function Actions({ at, edit }: { at: At; edit: (e: Edit) => Promise<boolean> }) {
  const does = (how: "up" | "down" | "copy" | "remove") => () => void edit({ action: "layers", at, how });
  return <div className="layer-actions">
    <button title="Earlier: drawn under the next" aria-label="Move earlier" onClick={does("up")}>↑</button>
    <button title="Later: drawn over the one before" aria-label="Move later" onClick={does("down")}>↓</button>
    <button onClick={does("copy")}>Copy</button>
    <button title="Undo brings it back" onClick={does("remove")}>Remove</button>
  </div>;
}

/** The buttons and menus the service offers here (api/doing.py). */
function Does({ does, edit }: { does: Doing[]; edit: (e: Edit) => Promise<boolean> }) {
  return <div className="layer-actions">{does.map((d, i) => d.menu
    ? <select key={i} aria-label={d.label} title={d.help} value="" onChange={e => void edit({ action: "do", what: d.what, at: d.at, arg: d.menu![Number(e.target.value)][1] })}>
      <option value="" disabled hidden>{d.label}</option>
      {d.menu.map(([label], n) => <option key={n} value={n}>{label}</option>)}</select>
    : <button key={i} title={d.help} onClick={() => void edit({ action: "do", what: d.what, at: d.at, arg: d.arg })}>{d.label}</button>)}</div>;
}

/** The maps of a grid in one go: what its rows and columns step through. */
function Fill({ start, fields, edit }: { start: NonNullable<Inspection["fill"]>; fields: NonNullable<Inspection["fields"]>; edit: (e: Edit) => Promise<boolean> }) {
  const { dims, names, times, ...was } = start;
  const [f, setF] = useState<Filling>(was);
  const put = (more: Partial<Filling>) => setF({ ...f, ...more });
  const on = (dim: string) => f.row_dim === dim || f.col_dim === dim;
  const first = on("runs") ? f.runs[0] ?? names[0][1] : f.run, at = times[first] ?? [];
  const time = at.length ? at.reduce((a, b) => Math.abs(b[1] - (f.time_s ?? a[1])) < Math.abs(a[1] - (f.time_s ?? a[1])) ? b : a)[1] : null;
  const count = (label: string, key: "rows" | "cols" | "every", max: number) => <label className="setting"><span>{label}</span>
    <input type="number" min={1} max={max} value={f[key]} onChange={e => put({ [key]: Math.min(max, Math.max(1, Math.round(Number(e.target.value)) || 1)) })} /></label>;
  const pick = (label: string, value: string, options: [string, string][], set: (v: string) => void) => <label className="setting"><span>{label}</span>
    <select value={value} onChange={e => set(e.target.value)}>{options.map(([k, v]) => <option key={v} value={v}>{k}</option>)}</select></label>;
  const many = (label: string, value: string[], options: [string, string][], set: (v: string[]) => void) => <label className="setting" data-wide={true}><span>{label}</span>
    <select multiple size={Math.min(8, options.length)} value={value} onChange={e => {
      const now = [...e.target.selectedOptions].map(o => o.value);
      set([...value.filter(v => now.includes(v)), ...now.filter(v => !value.includes(v))]); // (in the order chosen)
    }}>{options.map(([k, v]) => <option key={v} value={v}>{value.includes(v) && value.length > 1 ? `${value.indexOf(v) + 1}. ` : ""}{k}</option>)}</select></label>;
  return <>
    <p className="reach">Writes the maps once: runs and times set by hand are replaced, layers stay. Undo takes it back.</p>
    {count("Rows", "rows", 12)}{count("Columns", "cols", 12)}
    {pick("Rows are", f.row_dim, dims, row_dim => put({ row_dim }))}{pick("Columns are", f.col_dim, dims, col_dim => put({ col_dim }))}
    {on("runs") ? many("Runs (none: all)", f.runs, names, runs => put({ runs })) : pick("Run", f.run, names, run => put({ run }))}
    {at.length > 0 && pick(on("times") ? "First time" : "Time", String(time), at.map(([k, v]) => [k, String(v)]), v => put({ time_s: Number(v) }))}
    {on("times") && count("Every nth output", "every", 10000)}
    {on("heights") && <><label className="setting"><span>Heights (1, 3, 6 or 1:6:1)</span><input type="text" maxLength={1000} value={f.heights} onChange={e => put({ heights: e.target.value })} /></label>
      {pick("Heights in", f.zmode, [["km", "height"], ["Model level", "level"]], zmode => put({ zmode }))}</>}
    {on("fields") && many("Fields, one a map", f.fields, fields.map(x => [`${x.label} [${x.name}]`, x.name]), v => put({ fields: v }))}
    <button onClick={() => void edit({ action: "fill", ...f, time_s: time })}>Fill the grid</button>
  </>;
}

/** The values of a series or profile, each to replace, leave out or put back; and points of your own. */
function Values({ rev, at, edit, get }: { rev: number; at: At; edit: (e: Edit) => Promise<boolean>; get: Get }) {
  const [run, setRun] = useState<number>(), [data, setData] = useState<LineValues>(), [error, setError] = useState("");
  const [place, setPlace] = useState(""), [value, setValue] = useState("");
  useEffect(() => {
    const stop = new AbortController();
    get<LineValues>("values?" + query({ rev, panel: at.pid, layer: at.layer, run }), stop.signal)
      .then(v => { setData(v); setError(""); }).catch(e => { if (!stop.signal.aborted) setError((e as Error).message); });
    return () => stop.abort();
  }, [rev, run, at.pid, at.layer, get]);
  if (!data) return <p className="reach">{error || "Reading the values…"}</p>;
  const send = (how: "set" | "add" | "back" | "reset", more = {}) => edit({ action: "values", at, run: data.run!, how, ...more });
  const type = (key: number, text: string) => {
    const v = typedValue(text);
    if (v === undefined) { setError(`“${text}” is not a number: type a value, or blank to leave the point out.`); return; }
    setError("");
    void (v === "" ? send("back", { key }) : send("set", { key, value: v }));
  };
  const changed = data.rows.some(r => r.yours !== undefined) || data.gone > 0;
  return <>
    {data.runs.length > 1 && <label className="setting"><span>Run</span><select value={data.run ?? ""} onChange={e => setRun(Number(e.target.value))}>
      {data.runs.map(([name, k]) => <option key={k} value={k}>{name}</option>)}</select></label>}
    <p className="reach">Type a value to replace a point, “blank” to leave it out, or clear it to go back.</p>
    {(error || data.why) && <p role="alert">{error || data.why}</p>}
    {data.gone > 0 && <p className="reach">{data.gone} of your changes are at places this run does not have, and are not drawn.</p>}
    <div className="values"><table><thead><tr><th>{data.at}</th><th>Computed</th><th>Yours</th></tr></thead><tbody>
      {data.rows.map(r => { const now = r.yours === undefined ? "" : r.yours === null ? "blank" : String(r.yours); return <tr key={r.key}><td>{r.at}</td>
        <td>{r.added ? "added" : r.computed === null ? "–" : Number(r.computed.toPrecision(6))}</td>
        <td><input key={now} type="text" maxLength={40} aria-label={`Your value at ${r.at}`} defaultValue={now}
          onBlur={e => { if (e.target.value.trim() !== now) type(r.key, e.target.value); }}
          onKeyDown={e => { e.stopPropagation(); if (e.key === "Enter") e.currentTarget.blur(); }} /></td></tr>; })}
    </tbody></table></div>
    {data.run !== null && <form className="layer-actions" onSubmit={e => {
      e.preventDefault();
      const [x, v] = [typedValue(place), typedValue(value)];
      if (typeof x !== "number" || typeof v !== "number") { setError("Give the new point a place and a value."); return; }
      void send("add", { key: x, value: v }).then(ok => { if (ok) { setPlace(""); setValue(""); setError(""); } });
    }}><input type="text" size={8} aria-label={`New point: ${data.at}`} placeholder={data.at} value={place} onChange={e => setPlace(e.target.value)} />
      <input type="text" size={8} aria-label="New point: value" placeholder="Value" value={value} onChange={e => setValue(e.target.value)} /><button>Add point</button>
      {changed && <button type="button" title="In every run; Undo brings them back" onClick={() => void send("reset")}>↺ All as computed</button>}</form>}
  </>;
}

function Find({ rev, node, go, get }: { rev: number; node: string; go: (place: Place) => void; get: Get }) {
  const [words, setWords] = useState(""), [found, setFound] = useState<Found[]>();
  useEffect(() => {
    setFound(undefined);
    if (words.trim().length < 2) return;
    const stop = new AbortController();
    const timer = setTimeout(() => get<Found[]>("find?" + query({ rev, q: words, node }), stop.signal)
      .then(setFound).catch(() => {}), 200);
    return () => { clearTimeout(timer); stop.abort(); };
  }, [words, rev, node, get]);
  const pick = (f: Found) => { setWords(""); go({ node: f.node, tool: f.tool, row: f.row, fold: f.fold }); };
  return <div className="find">
    <input type="search" aria-label="Find a setting" placeholder="Find a setting: tick, colorbar…" maxLength={100} value={words}
      onChange={e => setWords(e.target.value)} onKeyDown={e => {
        if (e.key === "Enter" && found?.length) pick(found[0]);
        if (e.key === "Escape" && words) { e.preventDefault(); e.stopPropagation(); setWords(""); }
      }} />
    {found && <div className="found">
      {found.map((f, i) => <button key={i} onClick={() => pick(f)}>{f.label}<small>{f.section} · {f.place}</small></button>)}
      {!found.length && <p>No setting matches.</p>}
    </div>}
  </div>;
}

export function Row({ row, fields, focus, save, back }: { row: Setting; fields?: Inspection["fields"]; focus: boolean; save: Save; back: () => void }) {
  const wide = row.kind === "longtext" || row.kind === "multi" || row.kind === "cell";
  return <div className="setting" data-row={row.id} data-own={row.own} data-focus={focus} data-wide={wide} title={row.help || undefined}>
    <span>{row.label}</span>
    <Control row={row} fields={fields} save={save} />
    {row.own && <button className="back" title="Back to what it inherits" aria-label={"Reset " + row.label} onClick={back}>↺</button>}
  </div>;
}

function Control({ row, fields, save }: { row: Setting; fields?: Inspection["fields"]; save: Save }) {
  const { kind, label, value, options = [] } = row;
  if (kind === "toggle") return <input type="checkbox" aria-label={label} checked={!!value} onChange={e => void save(e.target.checked)} />;
  if (kind === "choice") return <select aria-label={label} value={options.findIndex(o => same(o[1], value))} onChange={e => void save(options[Number(e.target.value)][1])}>
    {options.map(([name], i) => <option key={i} value={i}>{name}</option>)}</select>;
  if (kind === "multi") {
    const on = (value as unknown[] | null) ?? [];
    return <div className="multi" role="group" aria-label={label}>{options.map(([name, v], i) => <label key={i}>
      <input type="checkbox" checked={on.some(o => same(o, v))} onChange={e => void save(e.target.checked ? [...on, v] : on.filter(o => !same(o, v)))} />{name}</label>)}</div>;
  }
  if (kind === "field") {
    const [op, base] = splitDeriv(String(value ?? ""), row.derivs);
    return <div className="pair"><FieldPicker fields={fields ?? []} title={label} value={base} choose={name => void save(name)} />
      {row.derivs && <select aria-label={label + " derivative"} value={op} onChange={e => void save(e.target.value ? e.target.value + "." + base : base)}>
        {row.derivs.map(([name, v]) => <option key={v} value={v}>{v ? name : "No derivative"}</option>)}</select>}</div>;
  }
  if (kind === "colour") return <Colour label={label} value={String(value ?? "")} blank={row.blank ? row.placeholder : undefined} save={save} />;
  if (kind === "size" || kind === "cell") {
    const names = kind === "size" ? ["Width", "Height"] : ["Row", "Column", "Rows tall", "Columns wide"];
    const from = (i: number) => kind === "cell" && i < 2 ? 1 : 0; // (shown from 1, kept from 0)
    const now = (value as number[] | null) ?? [];
    return <div className="pair">{names.map((name, i) => <label key={name}><small>{name}</small>
      <Typed number label={label + " " + name} text={String((now[i] ?? 0) + from(i))} save={text => save(now.map((v, k) => k === i ? Number(text) - from(i) : v))} /></label>)}</div>;
  }
  const number = kind === "number" || kind === "int";
  return <Typed number={number} long={kind === "longtext"} label={label} placeholder={row.placeholder} text={value === null || value === undefined ? "" : String(value)}
    save={text => save(!number ? text : text.trim() === "" ? null : Number.isFinite(Number(text)) ? Number(text) : text)} />; // (not a number: the service says so)
}
export const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
export function splitDeriv(name: string, derivs?: [string, string][]) {
  const at = name.indexOf("."), op = name.slice(0, at);
  return at > 0 && derivs?.some(d => d[1] === op) ? [op, name.slice(at + 1)] : ["", name];
}

/** A box typed in: Enter or leaving it saves, Escape puts it back, and so does a refusal. */
function Typed({ text, label, placeholder, number, long, save }: {
  text: string; label: string; placeholder?: string; number?: boolean; long?: boolean; save: (text: string) => Promise<boolean>;
}) {
  const box = useRef<HTMLInputElement & HTMLTextAreaElement>(null);
  useEffect(() => { if (box.current) box.current.value = text; }, [text]);
  const commit = () => {
    const el = box.current!;
    if (el.value !== text) void save(el.value).then(ok => { if (!ok && box.current) box.current.value = text; });
  };
  const props = { ref: box, defaultValue: text, placeholder, "aria-label": label, onBlur: commit,
    onKeyDown: (e: React.KeyboardEvent) => {
      if (e.key === "Enter" && !long) { e.preventDefault(); box.current!.blur(); }
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); box.current!.value = text; box.current!.blur(); }
    } };
  return long ? <textarea rows={6} {...props} /> : <input type="text" inputMode={number ? "decimal" : undefined} {...props} />;
}

/** The browser reports every colour passed over: the one left on is saved (its native change event). */
function Colour({ label, value, blank, save }: { label: string; value: string; blank?: string; save: Save }) {
  const box = useRef<HTMLInputElement>(null), last = useRef(save);
  last.current = save;
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    el.value = value || "#000000";
    const done = () => void last.current(el.value);
    el.addEventListener("change", done);
    return () => el.removeEventListener("change", done);
  }, [value]);
  return <div className="pair">
    {blank !== undefined && <label><input type="checkbox" checked={!value} onChange={e => void save(e.target.checked ? "" : "#000000")} />{blank || "none"}</label>}
    {(blank === undefined || value) && <input ref={box} type="color" aria-label={label} defaultValue={value || "#000000"} />}
  </div>;
}
