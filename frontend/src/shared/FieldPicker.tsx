import { useEffect, useRef, useState } from "react";
import { DEMO_WHY, isDemo, tabSource, type Field, type UserOff } from "./api";
import "./fieldPicker.css";

/** Sent on window after one of your fields is saved or deleted: detail {fields, user_off}. */
export const FIELDS_EVENT = "atmo3d:fields";
let savedOff: UserOff[] = [];
/** Your saved fields the open run cannot make (the run's user_off), listed under Your fields. */
export function knownOff(off: UserOff[] | undefined) { savedOff = off ?? []; }

type Draft = { previous?: string; name: string; label: string; units: string; expr: string };
type Check = { ok: boolean; why?: string; kind?: string };

async function editField(body: object) {
  const response = await fetch("api/user-fields?source_id=" + tabSource(), { method: "POST",
    headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Request refused");
  return result;
}

const fallback = new Map<string,string[]>();

function stored(key: string): string[] {
  const session = fallback.get(key);
  if (session) return session;
  try {
    const list = JSON.parse(localStorage.getItem(key) ?? "[]");
    if (Array.isArray(list)) return [...new Set(list.filter(x => typeof x === "string"))];
  } catch { /* Storage may be disabled. */ }
  return [];
}

function save(key:string,list:string[]) {
  try {
    localStorage.setItem(key,JSON.stringify(list));
    fallback.delete(key);
  } catch { fallback.set(key,list); }
}

export function recentFields(name:string,recent:string[]) {
  return [...new Set([name,...recent])].slice(0,12);
}

// (the service's optional aliases: the reader's role words, e.g. "reflectivity")
type Aliased = Field & { aliases?: string[] };
export const aliasesOf = (f: Field) => (f as Aliased).aliases ?? [];

export function matchingFields(fields:Field[],group:string,search:string,favorites:string[],recent:string[]) {
  const query=search.trim().toLowerCase();
  const exact=(f:Field)=>Number(f.name.toLowerCase()===query || aliasesOf(f).some(a=>a.toLowerCase()===query));
  return fields.filter(f=>{
    const included=group==="All fields" || (group==="Recent" ? recent.includes(f.name) :
      group==="Favorites" ? favorites.includes(f.name) : group==="Your fields" ? !!f.user :
      group==="Derived" ? f.derived : group===f.group);
    return included && [f.name,f.label,f.units,f.group,...aliasesOf(f)].join(" ").toLowerCase().includes(query);
  }).sort((a,b)=>group==="Recent" ? recent.indexOf(a.name)-recent.indexOf(b.name) :
    exact(b)-exact(a) || a.label.localeCompare(b.label) || a.name.localeCompare(b.name));
}

export function FieldPicker({ fields, value, choose, title, off = false }: {
  fields: Field[]; value: string; choose: (name: string) => void; title: string; off?: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [open, show] = useState(false);
  const [search, filter] = useState("");
  const [group, select] = useState("All fields");
  const [favorites, star] = useState<string[]>([]);
  const [recent, remember] = useState<string[]>([]);
  const groups = !open ? [] : [...new Set(["All fields", "Favorites", "Recent", "Your fields", "Derived", ...fields.map(f => f.group).sort()])];
  const results = open ? matchingFields(fields,group,search,favorites,recent) : [];
  const selected=fields.find(f=>f.name===value);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [check, setCheck] = useState<Check | null>(null);
  const [editError, setEditError] = useState("");
  const [saving, setSaving] = useState(false);
  const exprBox = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    setCheck(null);
    if (!draft?.name || !draft.expr.trim()) return;
    let live = true;
    const timer = setTimeout(() => editField({ action: "check", ...draft })
      .then(r => live && setCheck(r))
      .catch(e => live && setCheck({ ok: false, why: e instanceof Error ? e.message : String(e) })), 400);
    return () => { live = false; clearTimeout(timer); };
  }, [draft?.name, draft?.expr, draft?.previous]);
  function edit(next: Draft | null) { setDraft(next); setEditError(""); }
  function insert(name: string) {
    const box = exprBox.current, d = draft!;
    const at = box?.selectionStart ?? d.expr.length, end = box?.selectionEnd ?? at;
    setDraft({ ...d, expr: d.expr.slice(0, at) + name + d.expr.slice(end) });
    requestAnimationFrame(() => { box?.focus(); box?.setSelectionRange(at + name.length, at + name.length); });
  }
  async function submit(action: "save" | "delete") {
    const d = draft!;
    if (action === "delete" && !confirm("Delete " + d.previous + " from your fields file?")) return;
    setSaving(true); setEditError("");
    try {
      const result = await editField({ ...d, action, name: action === "delete" ? d.previous : d.name });
      knownOff(result.user_off);
      window.dispatchEvent(new CustomEvent(FIELDS_EVENT, { detail: { fields: result.fields, user_off: result.user_off } }));
      setDraft(null);
      filter(action === "save" ? d.name : ""); select("Your fields");
    } catch (e) { setEditError(e instanceof Error ? e.message : String(e)); }
    finally { setSaving(false); }
  }
  function reset() {
    filter(""); select("All fields");
    list.current?.scrollTo(0,0);
    input.current?.focus();
  }
  function pick(name: string) {
    if (name) save("atmo3d.recent",recentFields(name,recent));
    dialog.current!.close();
    choose(name);
  }
  return <>
    <button type="button" className="fieldChoice" aria-label={title + " field: " + (value || "Off")} onClick={() => {
      show(true); star(stored("atmo3d.stars")); remember(stored("atmo3d.recent").slice(0,12));
      dialog.current!.showModal(); reset();
    }}>{selected?.label || value || "Off"} ▾</button>
    <dialog className="picker field-browser" onClose={e => { e.stopPropagation(); show(false); edit(null); }} /* (React passes it on to a dialog this is in) */ ref={dialog} aria-label={title + " field browser"}
      onClick={e=>e.stopPropagation()} onKeyDown={e=>{
        e.stopPropagation();
        if(e.nativeEvent.isComposing) return;
        if(e.key==="Escape") {e.preventDefault();if(draft) edit(null); else dialog.current!.close();return;}
        if(e.target===input.current && e.key==="Enter") {
          e.preventDefault();
          if(results.length) { if(draft) insert(results[0].name); else pick(results[0].name); }
        }
        if(e.key!=="ArrowDown" && e.key!=="ArrowUp") return;
        const target=e.target as HTMLElement;
        if(target!==input.current && !target.matches(".pick-field")) return;
        e.preventDefault();
        const index=target===input.current ? -1 : Number(target.dataset.index);
        const next=index+(e.key==="ArrowDown"?1:-1);
        if(next<0) input.current?.focus();
        else list.current?.querySelector<HTMLButtonElement>('[data-index="'+next+'"]')?.focus();
      }}>
      <header><strong>{title}</strong>
        <input ref={input} type="search" aria-label="Search fields" placeholder="Variable, label, group or units"
          value={search} onChange={e=>{filter(e.target.value);list.current?.scrollTo(0,0);}}/>
        {!draft && <button type="button" disabled={isDemo()} title={isDemo() ? DEMO_WHY : undefined}
          onClick={() => edit({ name: "", label: "", units: "", expr: "" })}>New field</button>}
        {off && <button type="button" onClick={() => pick("")}>Off</button>}
        <button type="button" onClick={() => dialog.current!.close()}>Close</button>
      </header>
      <div className="picker-status">
        <span role="status">{group} · {results.length} results</span>
        <span>Selected · {value || "Off"}</span>
        <button type="button" onClick={reset}>Clear filters</button>
      </div>
      {draft && <form className="field-editor" onSubmit={e => { e.preventDefault(); e.stopPropagation(); /* (may sit inside a settings form) */ void submit("save"); }}>
        <strong className="wide">{draft.previous ? "Edit " + draft.previous : "New field"} · saved to your fields file, in every field list</strong>
        <label>Name<input required pattern="[A-Za-z]\w*" maxLength={64} value={draft.name} placeholder="grw_speed"
          title="Letters, digits and _, starting with a letter" onChange={e => setDraft({ ...draft, name: e.target.value })}/></label>
        <label>Label<input maxLength={120} value={draft.label} placeholder={draft.name || "Ground-relative wind speed"}
          onChange={e => setDraft({ ...draft, label: e.target.value })}/></label>
        <label>Units<input maxLength={40} value={draft.units} placeholder="m/s" onChange={e => setDraft({ ...draft, units: e.target.value })}/></label>
        <label className="wide">Expression<textarea ref={exprBox} required rows={2} maxLength={500} value={draft.expr}
          placeholder="hypot(u + umove, v + vmove)" onChange={e => setDraft({ ...draft, expr: e.target.value })}/></label>
        <small className="wide">Click a variable below to insert its name. Values are in the units the lists show.{" "}
          <code>umove</code>, <code>vmove</code>: the grid's motion (m/s, 0 on a fixed grid). Functions: sqrt, exp, log, log10, abs,
          hypot, minimum, maximum, where(cond, a, b), clip(x, lo, hi), sin, cos, arctan2 and more. Layer functions make a 2D column
          field: layer_mean(w, 0, 3), layer_integral, layer_max, layer_min (km above ground; <code>top</code> for the model top)
          and at_height(x, 1).</small>
        <span role="status" className={"wide " + (check ? check.ok ? "ok" : "bad" : "")}>
          {check ? check.ok ? "✓ " + check.kind : "✗ " + check.why : draft.name && draft.expr.trim() ? "Checking…" : ""}</span>
        {editError && <span role="alert" className="wide bad">{editError}</span>}
        <div className="wide">
          <button className="primary-action" disabled={saving || !check?.ok}>{saving ? "Saving…" : "Save field"}</button>
          {draft.previous && <button type="button" disabled={saving} onClick={() => void submit("delete")}>Delete</button>}
          <button type="button" onClick={() => edit(null)}>Cancel</button>
        </div>
      </form>}
      <div className="choices">
        <nav aria-label="Field categories">{groups.map(g => <button type="button" key={g} aria-pressed={group === g}
          onClick={() => {select(g);list.current?.scrollTo(0,0);}}>{g}</button>)}</nav>
        <div ref={list}>{!results.length && group !== "Your fields" && <p>No matching fields. Clear filters to browse all fields.</p>}
          {results.map((f,i) => {
            const marked = favorites.includes(f.name);
            return <div key={f.name}>
              <button type="button" aria-label={"Favorite " + f.name} aria-pressed={marked} onClick={() => {
                const next = marked ? favorites.filter(n => n !== f.name) : [...favorites, f.name];
                star(next); save("atmo3d.stars", next);
                if(marked && group==="Favorites") input.current?.focus();
              }}>{marked ? "★" : "☆"}</button>
              <button type="button" className="pick-field" data-index={i} aria-pressed={value === f.name}
                title={draft ? "Insert " + f.name : f.user ? "= " + f.user.expr : undefined}
                onClick={() => draft ? insert(f.name) : pick(f.name)}>
                {f.label || f.name}{value===f.name && " · Selected"}
                <small><code>{f.name}</code> · {f.units || "—"} · {f.group} · {f.ndim}D{f.derived && " · derived"}
                  {aliasesOf(f).length>0 && " · also "+aliasesOf(f).join(", ")}{f.user && " · = "+f.user.expr}</small>
              </button>
              {f.user?.editable && !draft && !isDemo() && <button type="button" aria-label={"Edit " + f.name}
                onClick={() => edit({ previous: f.name, name: f.name, label: f.user!.label, units: f.units, expr: f.user!.expr })}>Edit</button>}
            </div>;
          })}
          {group === "Your fields" && savedOff.filter(u => u.name).map(u => <div key={u.name} className="off-field">
            <span>{u.label} <small><code>{u.name}</code> · not on this run: {u.why}</small></span>
            {!draft && <button type="button" aria-label={"Edit " + u.name}
              onClick={() => edit({ previous: u.name, name: u.name, label: u.label, units: u.units, expr: u.expr })}>Edit</button>}
          </div>)}
          {group === "Your fields" && !draft && !results.length && !savedOff.length &&
            <p>No fields of your own yet. Use New field to define one from the variables here.</p>}
        </div>
      </div>
    </dialog>
  </>;
}
