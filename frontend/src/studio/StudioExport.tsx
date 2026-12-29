// Saving from the Figures Studio: the image, a script, animations, tables, templates, other runs and
// the check before them. The service does it all (api/exporting.py), one job at a time.
import { useCallback, useEffect, useRef, useState } from "react";
import { send } from "../shared/figures";
import { Row } from "./StudioInspector";
import { framesOf, type Edit, type ExportOptions, type Finding, type Job, type Place } from "./studio";

type Get = <T>(url: string, signal?: AbortSignal) => Promise<T>;
type Ask = Record<string, unknown> & { what: Job["what"] };
export type Saving = { job: Job | null; start: (ask: Ask) => void; replace: () => void; stop: () => void; clear: () => void };

/** The job the service is on or did last. settled: the figure's revision once no edit is on its way. */
export function useSaving(get: Get, settled: () => Promise<number>): Saving {
  const [job, setJob] = useState<Job | null>(null), asked = useRef<Ask>(undefined);
  useEffect(() => { get<Job | null>("job").then(j => { if (j?.running) setJob(j); }).catch(() => {}); }, [get]);
  useEffect(() => {
    if (!job?.running) return;
    const timer = setTimeout(() => get<Job | null>("job").then(setJob).catch(() => setJob(j => j && { ...j })), 500);
    return () => clearTimeout(timer);
  }, [job, get]);
  const start = useCallback(async (ask: Ask) => {
    asked.current = ask;
    try { setJob(await send<Job>("save", { rev: await settled(), ...ask })); }
    catch (e) { setJob({ what: ask.what, running: false, text: "", files: [], notes: [], exists: [], error: (e as Error).message }); }
  }, [settled]);
  return { job, start, replace: () => { if (asked.current && job) void start({ ...asked.current, replace: job.exists }); },
    stop: () => { void send("stop").catch(() => {}); }, clear: () => setJob(j => j?.running ? j : null) };
}

/** How the job is going, and what it asks. */
export function JobStatus({ saving: { job, replace, stop, clear } }: { saving: Saving }) {
  if (!job) return null;
  return <div className="job" role="status">
    {job.running && <p>● {job.text} <button onClick={stop}>Stop</button></p>}
    {job.error && <p role="alert">Could not save. {job.error}</p>}
    {!!job.exists.length && <><p>Replace {job.exists.length > 1 ? "these files" : "this file"}?</p>
      <ul>{job.exists.slice(0, 12).map(f => <li key={f}>{f}</li>)}{job.exists.length > 12 && <li>and {job.exists.length - 12} more</li>}</ul>
      <p><button onClick={replace}>Replace</button> <button onClick={clear}>Cancel</button></p></>}
    {!job.running && !job.error && job.text && <><p>{job.text}{job.files.length ? ":" : ""}</p>
      <ul>{job.files.map(f => <li key={f}>{f}</li>)}</ul></>}
    {job.notes.map((n, i) => <p key={i}>{n}</p>)}
  </div>;
}

export function ExportDialog({ rev, moved, get, edit, go, settled, saving, close }: {
  rev: number; moved: boolean; get: Get; edit: (e: Edit) => Promise<boolean>; go: (place: Place) => void;
  settled: () => Promise<number>; saving: Saving; close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [options, setOptions] = useState<ExportOptions>(), [error, setError] = useState("");
  const [path, setPath] = useState<string>(), [more, setMore] = useState(false), [caption, setCaption] = useState<string>();
  const [least, setLeast] = useState(7), [found, setFound] = useState<Finding[]>(), [busy, setBusy] = useState("");
  const [anim, setAnim] = useState({ fmt: "gif", step: 1, end: "", fps: 4, dpi: 110, loop: true, frames: false });
  const [csv, setCsv] = useState(true), [tex, setTex] = useState(true), [template, setTemplate] = useState("");
  const [runs, setRuns] = useState<[string, string][]>(), [picked, setPicked] = useState<string[]>([]), [typed, setTyped] = useState("");
  const [name, setName] = useState("figure"), [pattern, setPattern] = useState(""), [minutes, setMinutes] = useState("");
  useEffect(() => { dialog.current!.showModal(); }, []);
  useEffect(() => {
    const stop = new AbortController();
    setFound(undefined);
    get<ExportOptions>("export?rev=" + rev, stop.signal).then(o => { setOptions(o); setPath(p => p ?? o.path); })
      .catch(e => { if (!stop.signal.aborted) setError(e.message); });
    return () => stop.abort();
  }, [rev, get]);
  const where = path ?? "", { job, start } = saving, wait = !!job?.running;
  /** Something the page waits for, away from the job. */
  const during = async (what: string, does: () => Promise<void>) => {
    setBusy(what); setError("");
    try { await does(); } catch (e) { setError((e as Error).message); }
    setBusy("");
  };
  const download = () => during("Drawing the image…", async () => {
    const response = await fetch("api/studio/image?rev=" + await settled(), { cache: "no-store" });
    if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail ?? "The image could not be drawn.");
    const url = URL.createObjectURL(await response.blob()), a = document.createElement("a");
    a.href = url;
    a.download = decodeURIComponent(response.headers.get("X-File-Name") ?? "figure");
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  const shots = options ? framesOf(options.times, anim.step, anim.end === "" ? undefined : Number(anim.end)) : [];
  const ready = !!options && shots.length > 1 && shots.length <= options.most && !(anim.fmt === "mp4" && options.video);
  const count = (value: string, low: number, high: number) => Math.min(high, Math.max(low, Number(value) || low));
  return <dialog ref={dialog} className="studio-new studio-export" aria-label="Export the figure" onKeyDown={e => e.stopPropagation()}
    onClose={e => { e.stopPropagation(); if (e.target !== e.currentTarget) return; saving.clear(); close(); }}>
    <h2>Export</h2>
    <label className="line">Save as <input type="text" value={where} placeholder="~/figures/storm" onChange={e => setPath(e.target.value)} /></label>
    <p>On the computer atmo3d runs on, without an extension. The settings to reopen the figure are saved with it, in _src.</p>
    {options && <div className="studio-inspector inline">{options.sections.flatMap(s => s.rows).map(r => <Row key={r.id} row={r} focus={false}
      save={value => edit({ action: "set", at: figure, row: r.id, value })} back={() => void edit({ action: "back", at: figure, rows: [r.id] })} />)}</div>}
    <label><input type="checkbox" checked={more} onChange={e => setMore(e.target.checked)} />Also a Python script and the plotted data, to redraw it without atmo3d</label>
    {more && <label className="line">Caption <textarea rows={4} value={caption ?? options?.caption ?? ""} onChange={e => setCaption(e.target.value)} /></label>}
    {moved && <p role="alert">The slider shows another time. What is saved is at the figure's own: use Keep this time first to save this one.</p>}
    <div className="bar">
      <button disabled={wait || !where.trim()} onClick={() => start({ what: "image", path: where, more, caption: more ? caption ?? options?.caption : null })}>Save</button>
      <button disabled={!!busy} title="To the computer this page is on" onClick={download}>Download image</button>
      <button disabled={!!busy} title="Small or overlapping text, missing data, scales that differ" onClick={() => during("Checking…", async () => {
        setFound(await get<Finding[]>(`check?rev=${await settled()}&minimum=${least}`));
      })}>Check figure</button>
      <label>Warn below <input type="number" min={0} max={100} step={0.5} value={least} onChange={e => setLeast(count(e.target.value, 0, 100))} /> pt</label>
    </div>
    {busy && <p role="status">{busy}</p>}
    {error && <p role="alert">{error}</p>}
    <JobStatus saving={saving} />
    {found && <div className="findings"><p>{found.length ? `${found.length} to look at` : "Nothing found"}. Insets, annotations and images placed on the figure are not checked.</p>
      {found.map((f, i) => <div key={i}>{f.text}<button onClick={() => { go({ node: f.node, tool: f.tool, row: f.row, fold: f.fold }); dialog.current!.close(); }}>{f.label}</button></div>)}</div>}

    <details><summary>Animation (GIF or MP4)</summary>{options && (options.times.length < 2
      ? <p>There are no later times to step to with data in every panel. Time series and time–height panels show every time already.</p>
      : <><p>Every panel steps forward together from its own time. Saved as {where.trim() || "…"}.{anim.fmt}.</p>
        <div className="fields">
          <label>Format <select value={anim.fmt} onChange={e => setAnim({ ...anim, fmt: e.target.value })}><option value="gif">GIF</option><option value="mp4">MP4</option></select></label>
          <label>Every <input type="number" min={1} max={1000} value={anim.step} onChange={e => setAnim({ ...anim, step: Math.round(count(e.target.value, 1, 1000)) })} /> outputs</label>
          <label>Until <select value={anim.end} onChange={e => setAnim({ ...anim, end: e.target.value })}><option value="">the end</option>
            {options.times.slice(1).map(([label, t]) => <option key={t} value={t}>{label}</option>)}</select></label>
          <label>Frames per second <input type="number" min={0.2} max={50} step={0.5} value={anim.fps} onChange={e => setAnim({ ...anim, fps: count(e.target.value, 0.2, 50) })} /></label>
          <label>DPI <input type="number" min={30} max={600} step={10} value={anim.dpi} onChange={e => setAnim({ ...anim, dpi: Number(e.target.value) })}
            onBlur={e => setAnim({ ...anim, dpi: Math.round(count(e.target.value, 30, 600)) })} /></label>
          {anim.fmt === "gif" && <label><input type="checkbox" checked={anim.loop} onChange={e => setAnim({ ...anim, loop: e.target.checked })} />Loop</label>}
          <label><input type="checkbox" checked={anim.frames} onChange={e => setAnim({ ...anim, frames: e.target.checked })} />Also each frame as a PNG</label>
        </div>
        {anim.fmt === "mp4" && options.video && <p role="alert">{options.video}</p>}
        <p>{shots.length} frame{shots.length === 1 ? "" : "s"}{shots.length > 1 && `, ${shots[0][0]} to ${shots.at(-1)![0]}`}{shots.length > options.most && `: at most ${options.most}. Take fewer outputs or an earlier end.`}</p>
        <button disabled={wait || !ready || !where.trim()} onClick={() => start({ what: "animation", path: where, ...anim, end: anim.end === "" ? null : Number(anim.end) })}>Save animation</button></>)}
    </details>
    {options?.tables && <details><summary>Tables (CSV, LaTeX)</summary>
      <p>The numbers the table panels show, beside the image.</p>
      <div className="fields"><label><input type="checkbox" checked={csv} onChange={e => setCsv(e.target.checked)} />CSV</label>
        <label><input type="checkbox" checked={tex} onChange={e => setTex(e.target.checked)} />LaTeX</label>
        <button disabled={wait || !(csv || tex) || !where.trim()} onClick={() => start({ what: "tables", path: where, csv, tex })}>Save tables</button></div></details>}
    <details><summary>Template</summary>
      <p>The panels, layers and look without the runs. Open… lists it, and puts it on the run shown there. Kept in {options?.templates}.</p>
      <div className="fields"><label>Name <input type="text" value={template} onChange={e => setTemplate(e.target.value)} /></label>
        <button disabled={wait || !template.trim()} onClick={() => start({ what: "template", name: template })}>Save as template</button></div></details>
    <details onToggle={e => { if (e.currentTarget.open && !runs) get<[string, string][]>("runs").then(setRuns).catch(x => setError(x.message)); }}><summary>The same figure for other runs</summary>
      <p>Drawn for each run as a template would be, one image each. A run that fails does not stop the others.</p>
      <select multiple size={6} aria-label="Runs" value={picked} onChange={e => setPicked([...e.target.selectedOptions].map(o => o.value))}>
        {runs?.map(([label, p]) => <option key={p} value={p} title={p}>{label}</option>)}</select>
      {runs && !runs.length && <p>No other runs were found: type their folders.</p>}
      <label className="line">Other run folders, one per line <textarea rows={2} value={typed} onChange={e => setTyped(e.target.value)} /></label>
      <div className="fields">
        <label>Name <input type="text" value={name} onChange={e => setName(e.target.value)} /></label>
        <label>First panel's time (min) <input type="number" value={minutes} placeholder="as now" onChange={e => setMinutes(e.target.value)} /></label></div>
      <label className="line">Save as <input type="text" value={pattern} placeholder="each run's figures folder, or e.g. ~/figs/{run}/{name}" onChange={e => setPattern(e.target.value)} /></label>
      <button disabled={wait || !(picked.length || typed.trim())} onClick={() => start({ what: "runs", name, path: pattern, more, time: minutes === "" ? null : Number(minutes) * 60,
        runs: [...picked, ...typed.split("\n").map(s => s.trim()).filter(Boolean)] })}>Save for these runs</button></details>
    <div className="bar"><button onClick={() => dialog.current!.close()}>Close</button></div>
  </dialog>;
}
const figure = { level: "figure", kind: null, pid: null, iid: null, item: null, layer: null };
