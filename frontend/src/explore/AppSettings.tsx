// The atmo3d settings file (the server's config.KEYS) as a form: what the v2 viewer's
// gear window edits. Loaded when opened; saving rewrites the file and reloads it.
import { useState } from "react";

type Key = { name: string; section: string; label: string; help: string; kind: string; restart: boolean;
  advanced: boolean; value: unknown; source: string; problem: string };
type Form = { path: string; exists: boolean; error: string; sections: string[]; keys: Key[] };

const TITLES: Record<string, string> = { paths: "Folders and files", tracks: "Storm tracks", data: "Data", server: "Service" };
const listed = (kind: string) => kind === "dirs" || kind === "list";

/** The text a setting is edited as (lists one entry per line). */
export function shown(kind: string, value: unknown): string | boolean {
  if (kind === "bool") return value === true;
  if (listed(kind)) return Array.isArray(value) ? value.join("\n") : String(value ?? "");
  return value === null || value === undefined ? "" : String(value);
}

/** The value sent for a setting edited as text (the server coerces and checks it). */
export function parsed(kind: string, text: string | boolean): unknown {
  if (kind === "bool") return text === true;
  const t = String(text);
  if (listed(kind)) return t.split("\n").map(s => s.trim()).filter(Boolean);
  return t.trim();
}

async function call(init?: RequestInit) {
  const response = await fetch("api/config", { cache: "no-store", ...init });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Settings unavailable");
  return result as Form;
}

export function AppSettings() {
  const [form, setForm] = useState<Form>();
  const [edits, setEdits] = useState<Record<string, string | boolean>>({});
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  function load() {
    setError("");
    call().then(f => { setForm(f); setEdits({}); }).catch(e => setError(e instanceof Error ? e.message : String(e)));
  }
  async function save() {
    const values = Object.fromEntries(Object.entries(edits).map(([name, text]) =>
      [name, parsed(form!.keys.find(k => k.name === name)!.kind, text)]));
    setBusy(true); setError(""); setMessage("");
    try {
      const restart = form!.keys.some(k => k.restart && k.name in edits);
      const next = await call({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ values }) });
      setForm(next); setEdits({});
      setMessage("Saved to " + next.path + "." + (restart ? " Restart atmo3d for the settings marked restart." : ""));
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }
  function row(k: Key) {
    const value = k.name in edits ? edits[k.name] : shown(k.kind, k.value);
    const set = (v: string | boolean) => { setEdits({ ...edits, [k.name]: v }); setMessage(""); };
    const overridden = k.source.startsWith("command line") || k.source.startsWith("environment");
    return <label key={k.name} title={k.help}>
      {k.kind === "bool" ? <span><input type="checkbox" checked={value === true} onChange={e => set(e.target.checked)} /> {k.label}</span>
        : <>{k.label}{k.restart && <small> · restart</small>}
          {listed(k.kind) ? <textarea rows={Math.max(2, String(value).split("\n").length)} value={String(value)}
            placeholder="One per line" onChange={e => set(e.target.value)} />
            : <input type={k.kind === "int" ? "number" : "text"} value={String(value)}
              placeholder={k.kind.startsWith("auto") ? "auto" : ""} onChange={e => set(e.target.value)} />}</>}
      <small>{k.help}</small>
      {overridden && <small>In effect now: set by {k.source}. The file value applies when that is gone.</small>}
      {k.problem && <small role="alert" className="bad">{k.problem}</small>}
    </label>;
  }
  return <details className="layer-card preferences" onToggle={e => { if (e.currentTarget.open && !form) load(); }}>
    <summary>atmo3d settings</summary>
    <div className="layer stack app-settings">
      {form && <small>{form.path}{form.exists ? "" : " (not written yet: Save creates it)"}</small>}
      {form?.error && <small role="alert" className="bad">{form.error}</small>}
      {form?.sections.map(section => {
        const keys = form.keys.filter(k => k.section === section);
        return <fieldset key={section}><legend>{TITLES[section] ?? section}</legend>
          {keys.filter(k => !k.advanced).map(row)}
          {keys.some(k => k.advanced) && <details><summary>Advanced</summary>{keys.filter(k => k.advanced).map(row)}</details>}
        </fieldset>;
      })}
      {form && <div>
        <button className="primary-action" disabled={busy || !Object.keys(edits).length} onClick={() => void save()}>
          {busy ? "Saving…" : "Save settings"}</button>
        <button disabled={busy || !Object.keys(edits).length} onClick={() => { setEdits({}); setMessage(""); setError(""); }}>Revert</button>
        <button disabled={busy} onClick={load}>Reload</button>
      </div>}
      {message && <small role="status">{message}</small>}
      {error && <small role="alert" className="bad">{error}</small>}
    </div>
  </details>;
}
