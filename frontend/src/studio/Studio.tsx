// The Figures Studio (DEVELOPING.md, "Figures in v3"): the service holds the figure and draws it with
// matplotlib; here its picture is selected in and dragged on. A modal dialog, so Explore's own
// shortcuts stay off behind it (Explore's useShortcuts).
import "./studio.css";
import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import { openFigure, send, type Opening, type SceneNow } from "../shared/figures";
import { DividerBar } from "../shared/SplitTree";
import { ExportDialog, JobStatus, useSaving } from "./StudioExport";
import StudioInspector from "./StudioInspector";
import { Limit } from "../shared/Scale";
import { moved, stormTrack, type Storm } from "../shared/sending";
import { around, boxOf, cellsOf, colorMatrix, covered, VISION, corner, decodePicture, dividers, dropCell, freeCells, hit, joined, LAYOUTS, letterOf, MOST_LINES, linePath, middles, ownerOf, PART_NAMES, PEN_HELP, PENS, placeOf, pointsOf, rangeOf, regrid, reshaped, resized,
  selectedAt, separated, side, sidesOf, simplified, within,
  type AxisEnd, type Box, type Divider, type Edit, type Figure, type Mark, type Pen, type Picture, type Place, type Planned, type Point, type Selected, type Snap } from "./studio";

async function get<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch("api/studio/" + url, { cache: "no-store", signal });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : response.statusText);
  return result;
}

export default function Studio({ t, close, views, resend, scene, storms, storm, times: outputs }: { t: number; close: () => void;
  /** Explore's views open now, one sent again, and its tracked storms (storm: the active one). */
  views: string[]; resend: (view: string, panel: number, rev: number) => Promise<Figure>; storms: Storm[]; storm: number; times: number[];
  /** Explore's 3D view as it is now, if it is open. */
  scene: () => SceneNow | undefined }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [figure, setFigure] = useState<Figure>();
  const [picture, setPicture] = useState<Picture>();
  const [selected, setSelected] = useState<Selected>({ panel: null });
  const [place, setPlace] = useState<Place>({ node: "figure" }); // (whose settings are shown)
  const [frame, setFrame] = useState<number>();
  const [draft, setDraft] = useState(false);
  const [vision, setVision] = useState(""); // (how the picture is shown, never the figure)
  const [drawing, setDrawing] = useState(false);
  const [message, setMessage] = useState("");
  const [insetting, setInsetting] = useState(false); // (the next drag in a map draws an inset)
  const [pen, setPen] = useState<Pen>(); // (the mark being drawn)
  const [exporting, setExporting] = useState(false);
  const sceneNow = useRef(scene);
  sceneNow.current = scene;
  const latest = useRef<Figure>(undefined), queue = useRef<Promise<unknown>>(Promise.resolve());

  const select = useCallback((next: Selected) => {
    setSelected(next);
    setMessage("");
    const now = latest.current;
    if (now) setPlace(p => placeOf(now, next, p.tool));
  }, []);
  const show = useCallback((next: Figure) => {
    const times = latest.current?.times;
    if (times?.at !== next.times?.at || times?.labels.length !== next.times?.labels.length) setFrame(undefined);
    latest.current = next;
    setFigure(next);
    if (next.pick != null) select({ panel: next.pick }); // (what the edit made)
    if (next.pick_mark != null) {
      const mark = next.pick_mark;
      setSelected(s => ({ panel: s.panel, mark }));
      setPlace(p => ({ node: p.node, tool: "marks", fold: "ann:" + mark }));
    }
    setMessage(next.note ?? "");
    setSelected(s => s.panel === null || next.panels.some(p => p.id === s.panel || p.insets.includes(-s.panel!)) ? s : { panel: null });
  }, [select]);
  const settled = useCallback(async () => { await queue.current; return latest.current?.rev ?? 0; }, []);
  const saving = useSaving(get, settled);
  const go = useCallback((next: Place) => {
    if (next.tool === "export") { setExporting(true); return; }
    setPlace(next); setMessage(""); setSelected(s => selectedAt(next.node) ?? s); }, []);
  const reload = useCallback(() => get<Figure>("doc").then(show), [show]);
  /** One change after another, each on the revision the one before it left. False: refused. */
  const change = useCallback((make: (rev: number) => Promise<Figure>) => {
    const done = queue.current.then(async () => {
      try { show(await make(latest.current?.rev ?? 0)); return true; } catch (e) {
        if ((e as { stale?: boolean }).stale) await reload().catch(() => {});
        setMessage((e as Error).message);
        return false;
      }
    });
    queue.current = done;
    return done;
  }, [show, reload]);
  const edit = useCallback((e: Edit) => change(rev => send("edit", { rev, edit: e,
    scene: "kind" in e && e.kind === "scene" ? sceneNow.current() : undefined })), [change]);
  const step = (way: "undo" | "redo") => {
    setSelected(s => ({ ...s, mark: undefined })); // (the list of marks may be another)
    return change(rev => send(`step?rev=${rev}&way=${way}`));
  };
  const open = (what: Opening) => change(() => openFigure({ ...what,
    scene: what.layout?.panels.some(p => p.kind === "scene") ? scene() : undefined }));

  useEffect(() => {
    const modal = dialog.current!;
    modal.showModal();
    reload().catch(e => setMessage(String(e.message)));
    return () => modal.close();
  }, [reload]);

  const rev = figure?.panels.length ? figure.rev : undefined;
  const url = useRef("");
  useEffect(() => {
    if (rev === undefined) return;
    const stop = new AbortController();
    setDrawing(true);
    const timer = setTimeout(async () => { // (a drag along the slider asks once it settles)
      try {
        const query = new URLSearchParams({ rev: String(rev), draft: String(draft), ...frame === undefined ? {} : { frame: String(frame) } });
        const response = await fetch("api/studio/preview?" + query, { signal: stop.signal, cache: "no-store" });
        if (!response.ok) {
          const { detail } = await response.json().catch(() => ({ detail: "" }));
          if (response.status === 409) return void reload();
          throw new Error("Could not draw the figure. " + (typeof detail === "string" ? detail : ""));
        }
        const next = await decodePicture(response);
        if (stop.signal.aborted) return URL.revokeObjectURL(next.url);
        URL.revokeObjectURL(url.current);
        url.current = next.url;
        setPicture(next);
        setDrawing(false);
      } catch (e) {
        if (stop.signal.aborted) return;
        setDrawing(false);
        setMessage((e as Error).message);
      }
    }, frame === undefined ? 0 : 150);
    return () => { clearTimeout(timer); stop.abort(); };
  }, [rev, frame, draft, reload]);
  useEffect(() => () => URL.revokeObjectURL(url.current), []);

  const panel = figure?.panels.find(p => p.id === selected.panel);
  const times = figure?.times, now = times && (frame ?? times.at);
  const stale = !picture || picture.rev !== rev || (picture.frame ?? undefined) !== frame;
  return <dialog className="studio" ref={dialog} aria-label="Figures" onClose={e => { if (e.target === e.currentTarget) close(); /* (not a dialog inside it) */ }}
    onCancel={e => { if (e.target !== e.currentTarget) return; e.preventDefault(); if (pen) setPen(undefined); else if (insetting) setInsetting(false); else select({ panel: null }); }}
    onKeyDown={e => {
      const key = e.key.toLowerCase();
      if (!(e.ctrlKey || e.metaKey) || e.altKey || (key !== "z" && key !== "y") || (e.target as Element).closest("input:not([type=checkbox],[type=range],[type=color]),textarea")) return;
      e.preventDefault();
      void step(key === "y" || e.shiftKey ? "redo" : "undo");
    }}>
    <div className="bar topbar">
      <b>Figures</b>
      <NewDialog kinds={figure?.kinds ?? []} open={open} t={t} />
      <OpenMenu open={open} t={t} again={`${saving.job?.running} ${figure?.panels.length}`} />
      <button disabled={!figure?.undo} title="Undo (Ctrl+Z)" onClick={() => step("undo")}>↶ Undo</button>
      <button disabled={!figure?.redo} title="Redo (Ctrl+Shift+Z)" onClick={() => step("redo")}>↷ Redo</button>
      <label title="At most 96 dots per inch, to draw sooner"><input type="checkbox" checked={draft} onChange={e => setDraft(e.target.checked)} />Draft</label>
      {rev !== undefined && <select aria-label="Colours as seen" title="The picture as others see it, or printed in grey. The figure stays as it is" value={vision} onChange={e => setVision(e.target.value)}>
        <option value="">Full colour vision</option>{Object.keys(VISION).map(k => <option key={k}>{k}</option>)}</select>}
      {vision && <svg width="0" height="0" style={{ position: "absolute" }} aria-hidden="true"><filter id="studio-vision" colorInterpolationFilters="linearRGB">
        <feColorMatrix type="matrix" values={colorMatrix(VISION[vision])} /></filter></svg>}
      {rev !== undefined && <button title="Save the image, a script, an animation or a template" onClick={() => setExporting(true)}>Export…</button>}
      {rev !== undefined && <a href="api/studio/file" download="figure.json" title="The figure as a JSON file, which atmo3d 2.x opens too">Download JSON</a>}
      <button className="visibility" onClick={close}>Return to Explore</button>
    </div>
    <div className="studio-body">
      <nav aria-label="Figure contents">
        <button aria-pressed={selected.panel === null && !selected.part} onClick={() => select({ panel: null })}>Figure</button>
        {figure?.panels.map(p => <button key={p.id} aria-pressed={selected.panel === p.id} onClick={() => select({ panel: p.id })}>
          <strong>{p.letter}</strong> {p.title || p.kind}
          {p.layers.map((layer, i) => <small key={i}>{layer}</small>)}
        </button>)}
        {rev !== undefined && (selected.panel === null || panel) && <label>{panel ? `Title of panel ${panel.letter}` : "Figure title"}
          <TitleInput key={panel?.id ?? "figure"} text={(panel ? panel.title : figure?.suptitle) ?? ""}
            save={text => edit({ action: "title", panel: panel?.id ?? null, text })} /></label>}
      </nav>
      <div className="studio-middle">
      {figure && rev !== undefined && <Tools figure={figure} selected={selected} edit={edit} insetting={insetting} setInsetting={on => { setInsetting(on); if (on) setPen(undefined); }} views={views}
        pen={pen} setPen={next => { setPen(next); if (next) setInsetting(false); }}
        again={p => void change(rev => resend(p.sent!, p.id, rev))} />}
      {figure && rev !== undefined && <Tracks figure={figure} edit={edit} storms={storms} active={storm} times={outputs} offer={selected.panel === null} />}
      <div className="studio-stage" data-vision={vision || undefined}>
        {figure && picture && rev !== undefined
          ? <Canvas figure={figure} picture={picture} stale={stale} selected={selected} select={select} edit={edit} say={setMessage}
            insetting={insetting} inset={() => setInsetting(false)} pen={pen} drawn={() => setPen(undefined)} />
          : figure && rev === undefined ? <div className="studio-start"><p>Start a new figure, open a saved one or the example, or send a map from Explore's Export section.</p>
            {figure.earlier?.map(f => <button key={f.path} onClick={() => open({ path: f.path, t })}>{f.name}</button>)}</div>
          : <p>Drawing…</p>}
      </div>
      </div>
      {rev !== undefined && <StudioInspector rev={rev} place={place} go={go} edit={edit} get={get}
        top={picture && selected.mark !== undefined && <MarkTools picture={picture} selected={selected} edit={edit} frame={frame ?? null} gone={() => select({ panel: selected.panel })} />} />}
    </div>
    {times && <div className="bar timeline">
      <input type="range" aria-label="Time" min={0} max={times.labels.length - 1} value={now!} aria-valuetext={times.labels[now!]}
        onChange={e => { const i = Number(e.target.value); setFrame(i === times.at ? undefined : i); }} />
      <span>{times.labels[now!]}{frame === undefined ? "" : ` (figure is at ${times.labels[times.at]})`}</span>
      <button disabled={frame === undefined} onClick={() => setFrame(undefined)}>Figure's time</button>
      <button disabled={frame === undefined} title="Move the figure's panels to this time" onClick={() => edit({ action: "keep_time", frame: frame! })}>Keep this time</button>
    </div>}
    <div className="status" role="status">
      <span>{drawing ? "Updating…" : picture && `${picture.inches.map(v => v.toFixed(2)).join(" × ")} in · read ${picture.secs.read.toFixed(1)} s, drawn ${picture.secs.draw.toFixed(1)} s`}</span>
      <span>{message || (selected.part ? `Selected: ${PART_NAMES[selected.part] ?? selected.part}` : "")}</span>
      {picture?.code_error && <span>Your own code stopped at {picture.code_error}</span>}
      {!exporting && <JobStatus saving={saving} />}
      {picture?.missing.map(m => <span key={m}>No data in {m}</span>)}
    </div>
    {exporting && rev !== undefined && <ExportDialog rev={rev} moved={frame !== undefined} get={get} edit={edit} go={go} settled={settled} saving={saving} close={() => setExporting(false)} />}
  </dialog>;
}

/** What can be done to the panel or inset selected, or to the figure's grid. */
function Tools({ figure, selected: { panel: id }, edit, insetting, setInsetting, views, again, pen, setPen }: {
  pen?: Pen; setPen: (pen?: Pen) => void;
  views: string[]; again: (panel: Figure["panels"][number]) => void; figure: Figure; selected: Selected; edit: (e: Edit) => Promise<boolean>; insetting: boolean; setInsetting: (on: boolean) => void;
}) {
  const panel = figure.panels.find(p => p.id === id), host = id !== null && id < 0 ? figure.panels.find(p => p.insets.includes(-id)) : undefined;
  const maps = panel?.type === "plan" || panel?.type === "xsec";
  useEffect(() => { if (!maps && insetting) setInsetting(false); if (!panel && pen) setPen(undefined); });
  if (host) return <div className="bar studio-tools"><span>Inset of panel {host.letter}</span>
    <button onClick={() => edit({ action: "inset_do", panel: host.id, inset: -id!, how: "remove" })}>Remove</button></div>;
  if (!panel) return <div className="bar studio-tools">
    <KindMenu label="+ Panel…" kinds={figure.kinds} pick={kind => edit({ action: "add", kind, at: null })} />
    <StyleMenu own={figure.styles ?? []} edit={edit} />
    {!!figure.aside && <><span>{figure.aside} panel{figure.aside > 1 ? "s" : ""} not drawn: no room on this grid</span>
      <button onClick={() => edit({ action: "aside", how: "back" })}>Bring back</button>
      <button title="Undo brings them back" onClick={() => edit({ action: "aside", how: "forget" })}>Remove</button></>}
  </div>;
  const sides = sidesOf(figure, panel);
  return <div className="bar studio-tools"><span>Panel {panel.letter}</span>
    <button title="Split into two side by side; the copy shares its layers" onClick={() => edit({ action: "split", panel: panel.id, way: "across" })}>Split ◫</button>
    <button title="Split into two, one above the other; the copy shares its layers" onClick={() => edit({ action: "split", panel: panel.id, way: "down" })}>Split ⊟</button>
    <select aria-label="Merge" value="" disabled={!sides.length} title="Take the place of what is on one side. The panels there go; Undo brings them back"
      onChange={e => edit({ action: "merge", panel: panel.id, side: e.target.value as typeof sides[number] })}>
      <option value="" disabled hidden>Merge…</option>
      {sides.map(s => <option key={s} value={s}>{s === "left" || s === "right" ? `Over the ${s}` : `Over ${s}`}</option>)}
    </select>
    {maps && <button aria-pressed={insetting} title="Then drag a box over what to zoom in on" onClick={() => setInsetting(!insetting)}>Draw inset</button>}
    <select aria-label="Draw a mark" title="Draw a front, curve, text or shape on this panel" value={pen ? PENS.indexOf(pen) : ""} onChange={e => setPen(PENS[Number(e.target.value)])}>
      <option value="" disabled hidden>Draw…</option>
      {PENS.map((p, i) => <option key={i} value={i}>{p.name}</option>)}
    </select>
    <button onClick={() => edit({ action: "panel", panel: panel.id, how: "copy" })}>Copy</button>
    <button disabled={figure.panels.length === 1} title="Its cell stays empty; Undo brings it back (Delete)" onClick={() => edit({ action: "panel", panel: panel.id, how: "remove" })}>Remove</button>
    {panel.sent && <button disabled={!views.includes(panel.sent)} onClick={() => again(panel)}
      title={views.includes(panel.sent) ? `Show what ${panel.sent} shows in Explore now. This panel's title and look stay; Undo goes back` : `${panel.sent} is not open in Explore`}>↻ {panel.sent}</button>}
    <select aria-label="Kind of panel" title="What it shows is replaced; Undo brings it back" value={panel.type}
      onChange={e => edit({ action: "panel", panel: panel.id, how: "kind", kind: e.target.value })}>
      {figure.kinds.map(([label, kind]) => <option key={kind} value={kind}>{label}</option>)}
    </select>
    {insetting && <span>Drag a box in the panel. Esc cancels.</span>}
    {pen && <span>{PEN_HELP[pen.by]} Esc cancels.</span>}
  </div>;
}

const STYLES = [["default", "Publication"], ["talk", "Presentation"], ["ams", "AMS journal"], ["dark", "Dark"]];

/** The figure's look: a preset, one of the user's own, or this one saved by a name. */
function StyleMenu({ own, edit }: { own: string[]; edit: (e: Edit) => Promise<boolean> }) {
  const [name, setName] = useState<string>();
  if (name !== undefined) return <form className="bar" onSubmit={e => {
    e.preventDefault();
    const replace = own.includes(name.trim());
    if (!name.trim() || replace && !window.confirm(`Replace your style ${name.trim()}?`)) return;
    void edit({ action: "style", how: "keep", name: name.trim(), replace }).then(ok => { if (ok) setName(undefined); });
  }}><input type="text" autoFocus maxLength={100} aria-label="Name of the style" placeholder="Name of the style" value={name} onChange={e => setName(e.target.value)}
    onKeyDown={e => { e.stopPropagation(); if (e.key === "Escape") { e.preventDefault(); setName(undefined); } }} />
    <button disabled={!name.trim()}>Save style</button><button type="button" onClick={() => setName(undefined)}>Cancel</button></form>;
  return <select aria-label="Style" value="" title="Fonts, labels, frames and where the colorbars go, on the whole figure. Panels and layers stay; Undo goes back" onChange={e => {
    const [how, ...rest] = e.target.value.split(":");
    if (how === "keep") setName(""); else void edit({ action: "style", how: how as "preset" | "own", name: rest.join(":") });
  }}>
    <option value="" disabled hidden>Style…</option>
    {STYLES.map(([key, label]) => <option key={key} value={"preset:" + key}>{label}</option>)}
    {!!own.length && <optgroup label="Yours">{own.map(s => <option key={s} value={"own:" + s}>{s}</option>)}</optgroup>}
    <option value="keep:">Save this look as a style…</option>
  </select>;
}

/** The mark selected: when it was drawn, when it shows, and drawing it again at the time shown. */
function MarkTools({ picture, selected, edit, frame, gone }: { picture: Picture; selected: Selected; edit: (e: Edit) => Promise<boolean>; frame: number | null; gone: () => void }) {
  const mark = picture.marks.find(m => m.index === selected.mark && (selected.panel === null || m.panel === selected.panel));
  if (!mark) return <div className="bar studio-tools"><span>This mark does not show at this time.</span></div>;
  const does = (how: Extract<Edit, { action: "mark_do" }>["how"]) => edit({ action: "mark_do", index: mark.index, how, panel: mark.panel, frame });
  return <div className="bar studio-tools" role="group" aria-label="Mark selected"><span>{mark.name}{mark.held && <b> · held: drawn at {mark.time}, not at this time</b>}</span>
    {mark.held && <button title="A copy to reshape, shown from this time on. The one drawn before stays as it is until then" onClick={() => does("again")}>Draw again at this time</button>}
    {mark.held && <button title="Later than this time it does not show" onClick={() => does("end")}>Ends here</button>}
    <select aria-label="Shows" value={mark.show} onChange={e => does(e.target.value as "all" | "hold" | "once")}>
      <option value="all">At every time</option><option value="hold">From when it was drawn</option><option value="once">Only when it was drawn</option></select>
    <button title="Undo brings it back (Delete)" onClick={() => void does("remove").then(ok => { if (ok) gone(); })}>Remove</button>
  </div>;
}

/** The figure keeps the storm tracks it was made with: says when one has changed since, and takes it only when asked. */
function Tracks({ figure, edit, storms, active, times, offer }: {
  figure: Figure; edit: (e: Edit) => Promise<boolean>; storms: Storm[]; active: number; times: number[]; offer: boolean;
}) {
  const [kept, keep] = useState<string[]>([]); // (changes seen, and left as they were)
  return <>{figure.tracks?.map(t => {
    const storm = t.explore ? storms.find(s => s.name === t.name) : undefined, now = stormTrack(storm);
    const key = t.run + JSON.stringify(now?.fixes ?? t.name);
    if (t.name && !kept.includes(key) && (t.changed || (t.points.length && now && moved(t.points, storm!.track, times))))
      return <div key={t.run} className="bar studio-tools" role="status"><span>{t.name}{t.explore ? " in Explore" : ""} has changed since this figure took it{figure.tracks!.length > 1 && ` (${t.label})`}.</span>
        <button onClick={() => edit({ action: "track", run: t.run, track: now })}>Use the new track</button>
        <button onClick={() => keep([...kept, key])}>Keep this one</button></div>;
    const first = stormTrack(storms[active]);
    return offer && t.here && !t.name && first && <div key={t.run} className="bar studio-tools"><span>{t.label} has no storm track here.</span>
      <button onClick={() => edit({ action: "track", run: t.run, track: first })}>Use {first.name} from Explore</button></div>;
  })}</>;
}

function KindMenu({ label, kinds, pick }: { label: string; kinds: Figure["kinds"]; pick: (kind: string) => void }) {
  return <select aria-label="Add a panel" value="" onChange={e => pick(e.target.value)}>
    <option value="" disabled hidden>{label}</option>
    {kinds.map(([name, kind]) => <option key={kind} value={kind}>{name}</option>)}
  </select>;
}

/** A new figure drawn as a grid: any size, cells joined by dragging over them, a kind for each panel. */
function NewDialog({ kinds, open, t }: { kinds: Figure["kinds"]; open: (what: Opening) => void; t: number }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const preset = (l: typeof LAYOUTS[number]) => ({ rows: l.rows.length, cols: l.rows[0].length, heights: l.heights,
    panels: cellsOf(l.rows).map((cell, i): Planned => ({ cell, kind: l.kinds[i] })) });
  const [plan, setPlan] = useState(() => preset(LAYOUTS[0]));
  const [touched, touch] = useState(false); // (until then a size asked for is a plain grid, not the first layout stretched)
  const [picked, pick] = useState<{ from: Planned["cell"]; to: Planned["cell"] }>(); // (a press, and where it was dragged)
  const dragging = useRef(false);
  const { rows, cols, panels, heights } = plan;
  const chosen = picked ? covered(panels, picked.from, picked.to) : [];
  const change = (next: Partial<typeof plan>) => { setPlan({ ...plan, ...next }); pick(undefined); touch(true); };
  const size = (r: number, c: number) => change({ rows: r, cols: c, panels: regrid(touched ? panels : [], r, c), heights: r === rows ? heights : undefined });
  const setKind = (kind: string) => { touch(true); setPlan({ ...plan, panels: panels.map(p => !chosen.length || chosen.includes(p) ? { ...p, kind } : p) }); };
  const shown = chosen.length ? chosen : panels, kind = shown.every(p => p.kind === shown[0].kind) ? shown[0].kind : "";
  const count = (label: string, now: number, set: (n: number) => void) => <label>{label} <select value={now} onChange={e => set(Number(e.target.value))}>
    {Array.from({ length: MOST_LINES }, (_, i) => <option key={i}>{i + 1}</option>)}</select></label>;
  const area = ([r, c, h, w]: Planned["cell"]) => ({ gridArea: `${r + 1} / ${c + 1} / span ${h} / span ${w}` });
  const tracks = (r: number, c: number, hs?: number[]) => ({ gridTemplateColumns: `repeat(${c},minmax(0,1fr))`,
    gridTemplateRows: (hs ?? Array(r).fill(1)).map(h => `minmax(0,${h}fr)`).join(" ") });
  return <>
    <button onClick={() => dialog.current!.showModal()}>New…</button>
    <dialog ref={dialog} className="studio-new" aria-label="New figure" onKeyDown={e => e.stopPropagation()} onClose={e => e.stopPropagation()}
      onPointerUp={() => { dragging.current = false; }}>
      <h2>New figure</h2>
      <div className="layouts" role="group" aria-label="Start from">{LAYOUTS.map(l =>
        <button key={l.name} onClick={() => change(preset(l))}>
          <span className="cells" style={tracks(l.rows.length, l.rows[0].length, l.heights)}>{cellsOf(l.rows).map((cell, i) => <i key={i} style={area(cell)} />)}</span>{l.name}</button>)}</div>
      <div className="bar">{count("Rows", rows, n => size(n, cols))}{count("Columns", cols, n => size(rows, n))}
        <label>{chosen.length ? `Selected (${chosen.length})` : "All panels"} <select aria-label="Kind of panel" value={kind} onChange={e => setKind(e.target.value)}>
          <option value="" disabled hidden>Several kinds</option>
          {kinds.map(([name, k]) => <option key={k} value={k}>{name}</option>)}</select></label>
        <button disabled={chosen.length < 2} onClick={() => change({ panels: joined(panels, chosen) })}>Join</button>
        <button disabled={!chosen.some(p => p.cell[2] * p.cell[3] > 1)} onClick={() => change({ panels: separated(panels, chosen) })}>Separate</button></div>
      <div className="cells chosen" role="group" aria-label="Panels" style={tracks(rows, cols, heights)}>{panels.map((p, i) => <button key={p.cell.join()} style={area(p.cell)}
        aria-pressed={chosen.includes(p)} title={kinds.find(k => k[1] === p.kind)?.[0]}
        onPointerDown={e => {
          if (e.button !== 0) return;
          e.currentTarget.releasePointerCapture(e.pointerId); // (a finger's stays on the cell it began in)
          dragging.current = true;
          pick({ from: e.shiftKey && picked ? picked.from : p.cell, to: p.cell });
        }}
        onPointerEnter={e => { if (dragging.current && e.buttons && picked) pick({ ...picked, to: p.cell }); }}
        onClick={e => { if (!e.detail) pick({ from: e.shiftKey && picked ? picked.from : p.cell, to: p.cell }); /* (by keyboard) */ }}>
        <strong>{letterOf(i)}</strong><span>{kinds.find(k => k[1] === p.kind)?.[0]}</span></button>)}</div>
      <p>Click a panel to choose its kind, or drag over several to change or join them. Every panel starts at the time Explore shows;
        <strong> Fill the grid with maps</strong>, in the figure's Layout settings, then steps them through times, heights, fields or runs. Undo brings back the figure open now.</p>
      <div className="bar"><button onClick={() => { dialog.current!.close(); open({ t, layout: { heights, panels } }); }}>Create</button>
        <button onClick={() => dialog.current!.close()}>Cancel</button></div>
    </dialog>
  </>;
}

function OpenMenu({ open, t, again }: { open: (what: Opening) => void; t: number; again: string }) {
  const [saved, setSaved] = useState<{ group: string; name: string; path: string }[]>([]);
  const [error, setError] = useState("");
  const file = useRef<HTMLInputElement>(null);
  useEffect(() => { get<typeof saved>("saved").then(setSaved).catch(e => setError(e.message)); }, [again]); // (again: something was opened or saved)
  return <>
    <select aria-label="Open a figure" value="" title={error || "Replaces the figure shown; Undo brings it back"} onChange={e => {
      const v = e.target.value;
      if (v === "file") file.current?.click(); else if (v === "example") open({ t }); else open({ path: v, t });
    }}>
      <option value="" disabled hidden>Open…</option>
      <option value="example">Example: maps at several times</option>
      <option value="file">A figure's or template's JSON file…</option>
      {[...new Set(saved.map(s => s.group))].map(group => <optgroup key={group} label={group}>
        {saved.filter(s => s.group === group).map(s => <option key={s.path} value={s.path}>{s.name}</option>)}
      </optgroup>)}
    </select>
    {error && <small>{error}</small>}
    <input hidden ref={file} type="file" accept=".json" onChange={async e => {
      const chosen = e.target.files?.[0];
      e.target.value = "";
      if (!chosen) return;
      const text = await chosen.text();
      let doc: unknown;
      try { doc = JSON.parse(text); } catch { setError("That file is not JSON."); return; }
      setError("");
      open({ doc, t });
    }} />
  </>;
}

/** A title being typed: Enter or leaving it saves, Escape puts it back. */
function TitleInput({ text, save, done, autoFocus }: { text: string; save: (text: string) => void; done?: () => void; autoFocus?: boolean }) {
  const [value, setValue] = useState(text);
  const dropped = useRef(false);
  useEffect(() => setValue(text), [text]);
  return <input type="text" maxLength={1000} autoFocus={autoFocus} aria-label="Title" value={value} onChange={e => setValue(e.target.value)}
    onBlur={() => { if (!dropped.current && value !== text) save(value); dropped.current = false; done?.(); }}
    onKeyDown={e => {
      e.stopPropagation();
      if (e.key === "Enter") e.currentTarget.blur();
      else if (e.key === "Escape") { e.preventDefault(); dropped.current = true; setValue(text); e.currentTarget.blur(); }
    }} />;
}

const DRAGGED = 4; // (pixels a press must move to be a drag)
type Drag = { what: Selected; from: Point; to: Point; moved: boolean; px: Point; inset?: boolean; /** What a pen drew. */ line?: Point[]; grip?: { index: number; panel: number; name: string }; /** Pressed on. */ limit?: AxisEnd };

function Canvas({ figure, picture, stale, selected, select, edit, say, insetting, inset, pen, drawn }: {
  pen?: Pen; drawn: () => void;
  figure: Figure; picture: Picture; stale: boolean; selected: Selected; select: (s: Selected) => void;
  edit: (e: Edit) => Promise<boolean>; say: (text: string) => void;
  insetting: boolean; inset: () => void; // (inset: one was drawn)
}) {
  const [W, H] = picture.size, boxes = useMemo(() => new Map(picture.boxes), [picture]);
  const svg = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<Drag>();
  const [typing, setTyping] = useState<{ panel: number | null; box: Box }>();
  const [limit, setLimit] = useState<AxisEnd>(); // (being typed over)
  // Where panels were just dropped, shown until matplotlib's own picture of it comes.
  const [dropped, setDropped] = useState<{ from: Box; to: Box }[]>([]);
  const [draft, setDraft] = useState<Point[]>([]); // (a line being drawn, point after point)
  const [bent, setBent] = useState<{ mark: Mark; pts: Point[] }>(); // (as it was let go, until the picture has it)
  useEffect(() => { setDropped([]); setTyping(undefined); setLimit(undefined); setBent(undefined); }, [picture]);
  useEffect(() => setDraft([]), [pen, selected.panel, picture.frame]);
  /** The pen's mark, drawn through points of the picture. */
  const draw = (points: Point[]) => {
    const least = pen!.by === "click" ? 1 : pen!.kind === "polygon" ? 3 : 2;
    if (points.length < least) { say(`It needs ${least} points.`); return; }
    void edit({ action: "draw", kind: pen!.kind, front: pen!.front, panel: selected.panel!, points, frame: picture.frame }).then(ok => { if (ok) drawn(); });
  };
  const scaled = (pts: Point[]) => pts.map(([x, y]): Point => [x * W, y * H]);

  const at = (e: PointerEvent): Point => {
    const r = svg.current!.getBoundingClientRect();
    return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height];
  };
  const panelOf = (id: number | null) => figure.panels.find(p => p.id === id);
  /** Where the drag would put what is dragged, and the edit that does it. */
  const target = (d: Drag): { box?: Box; ok: boolean; edit?: Edit; moves?: { from: Box; to: Box }[]; why?: string } => {
    const { panel: id, part } = d.what;
    if (d.inset) {
      const box = id === null ? undefined : boxes.get(id);
      return box ? { ok: true, box: boxOf(box, d.from, d.to), edit: { action: "inset", panel: id!, start: d.from, end: d.to, frame: picture.frame } } : { ok: false };
    }
    if (d.line) return { ok: true };
    if (d.grip) return { ok: true, edit: { action: "mark", index: d.grip.index, panel: d.grip.panel, grip: d.grip.name,
      start: d.from, end: d.to, frame: picture.frame } };
    const snapped = (s: Snap, extra: { part: string; panel: number | null; inset?: number }) =>
      ({ ok: true, box: s.box, edit: { action: "key", location: s.location, ...extra } as Edit });
    if (part === "colorbar") {
      const served = picture.parts.find(p => p.part === part && within(p.box, d.from))?.panels.map(i => boxes.get(i)).filter(b => b !== undefined) ?? [];
      return snapped(side(served.length ? around(served) : [0, 1, 0, 1], d.to), { part, panel: null });
    }
    if (part === "legend" || part === "own legend" || part === "figure legend")
      return snapped(corner((id !== null && boxes.get(id)) || [0, 1, 0, 1], d.to), { part, panel: id });
    if (id !== null && id < 0) {
      const host = figure.panels.find(p => p.insets.includes(-id)), box = host && boxes.get(host.id);
      return box ? snapped(corner(box, d.to), { part: "inset", panel: host.id, inset: -id }) : { ok: false };
    }
    const panel = panelOf(id), cell = panel && dropCell(figure, picture, panel, d.to), from = id !== null && boxes.get(id);
    if (!panel || !cell || !from) return { ok: false };
    const other = cell.other === undefined ? undefined : boxes.get(cell.other);
    return { ok: cell.ok, box: cell.box, why: cell.ok ? undefined : "Only panels of the same shape can swap.",
      edit: { action: "place", panel: panel.id, row: cell.row, col: cell.col },
      moves: [{ from, to: cell.box }, ...other ? [{ from: other, to: from }] : []] };
  };
  const drop = (d: Drag) => {
    if (d.line) { draw(pen!.by === "sketch" ? simplified(scaled(d.line), W / 300).slice(0, 300).map(([x, y]) => [x / W, y / H]) : [d.from, d.to]); return; }
    const to = target(d), mark = d.grip && picture.marks.find(m => m.index === d.grip!.index && m.panel === d.grip!.panel);
    if (mark?.grips.p0) setBent({ mark, pts: reshaped(pointsOf(mark), d.grip!.name, d.from, d.to) });
    if (!to.ok || !to.edit) { if (to.why) say(to.why); return; }
    if (to.moves) setDropped(to.moves);
    void edit(to.edit).then(ok => { if (!ok) { setDropped([]); setBent(undefined); } else if (d.inset) inset(); });
  };
  const over = drag?.moved ? target(drag) : undefined;
  const outlined = selected.part
    ? picture.parts.filter(p => p.part === selected.part && (selected.panel === null || p.panel === selected.panel) && (selected.bar === undefined || p.panels.includes(selected.bar))).map(p => p.box)
    : [selected.panel === null ? undefined : boxes.get(selected.panel)].filter(b => b !== undefined);
  const rect = ([l, r, t, b]: Box) => ({ x: l * W, y: t * H, width: Math.max(0, r - l) * W, height: Math.max(0, b - t) * H });
  /** A piece of the picture, drawn somewhere else. */
  const piece = (from: Box, to: Box, key?: number, opacity?: number) => {
    const f = rect(from);
    return <svg key={key} {...rect(to)} viewBox={`${f.x} ${f.y} ${f.width} ${f.height}`} opacity={opacity}>
      <image href={picture.url} width={W} height={H} /></svg>;
  };
  const lifted = drag?.moved && !drag.grip && !drag.inset && !drag.line && !drag.what.part && drag.what.panel !== null ? boxes.get(drag.what.panel) : undefined;

  return <div className="studio-picture" data-stale={stale} style={{ aspectRatio: `${W} / ${H}`, width: `min(100cqw, calc(100cqh * ${W / H}))` }}>
    <svg ref={svg} viewBox={`0 0 ${W} ${H}`} tabIndex={0} role="application"
      aria-label="Figure preview. Select a panel, then use the arrow keys to move it to the next cell." data-dragging={!!drag?.moved} data-insetting={insetting || !!pen}
      onPointerDown={e => {
        if (e.button !== 0 || !e.isPrimary) return;
        const from = at(e), name = (e.target as Element).getAttribute("data-grip");
        const mark = name === null ? undefined : picture.marks[Number((e.target as Element).getAttribute("data-mark"))];
        const on = insetting || pen ? figure.panels.find(p => p.id === selected.panel) : undefined, box = on && boxes.get(on.id);
        if (on && !(box && within(box, from))) { say(`Start inside panel ${on.letter}.`); return; }
        if (pen && on) {
          if (stale) { say("Wait for the picture to update."); return; }
          if (pen.by === "click") { draw([from]); return; }
          if (pen.by === "points") {
            const last = draft[draft.length - 1]; // (a double-click's second press adds none)
            if (!last || Math.hypot((last[0] - from[0]) * W, (last[1] - from[1]) * H) > W / 200) setDraft([...draft, from]);
            return;
          }
        }
        const end = picture.limits[Number((e.target as Element).getAttribute("data-limit") ?? -1)];
        const what = on ? { panel: on.id } : end ? ownerOf(picture, end) : mark ? { panel: mark.panel, mark: mark.index } : hit(picture, from);
        if (!on) select(what);
        setDrag({ what, from, to: from, moved: false, px: [e.clientX, e.clientY], inset: insetting && !!on, line: pen && on ? [from] : undefined, grip: on ? undefined : mark && { index: mark.index, panel: mark.panel, name: name! }, limit: end });
        e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onPointerMove={e => {
        if (!drag || stale) return; // (places of a picture out of date are not the figure's)
        if (!drag.moved && Math.hypot(e.clientX - drag.px[0], e.clientY - drag.px[1]) < DRAGGED) return;
        if (drag.limit && drag.limit.axis !== "bar") return; // (an axis goes with its panel, which is dragged by itself)
        const to = at(e), box = drag.line && boxes.get(drag.what.panel!);
        const inside: Point = box ? [Math.min(box[1], Math.max(box[0], to[0])), Math.min(box[3], Math.max(box[2], to[1]))] : to;
        setDrag({ ...drag, to: inside, moved: true, line: drag.line && pen?.by === "sketch" ? [...drag.line, inside] : drag.line });
      }}
      onPointerUp={() => { if (drag?.moved && !stale) drop(drag); else if (drag?.limit && !stale) setLimit(drag.limit); setDrag(undefined); }}
      onDragStart={e => e.preventDefault()}
      onPointerCancel={() => setDrag(undefined)}
      onContextMenu={e => { // (a point of a line: out)
        const [name, i] = ["data-grip", "data-mark"].map(k => (e.target as Element).getAttribute(k)), mark = i ? picture.marks[Number(i)] : undefined;
        if (!mark || name?.[0] !== "p" || stale) return;
        e.preventDefault();
        void edit({ action: "mark_do", index: mark.index, how: "point", panel: mark.panel, point: Number(name.slice(1)), frame: picture.frame });
      }}
      onDoubleClick={e => {
        if (pen) { if (pen.by === "points") draw(draft); return; }
        const r = svg.current!.getBoundingClientRect();
        const p: Point = [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height];
        const title = picture.parts.find(q => (q.part === "title" || q.part === "suptitle") && within(q.box, p));
        if (title && !stale) setTyping({ panel: title.part === "title" ? title.panel : null, box: title.box });
      }}
      onKeyDown={e => {
        if (e.key === "Escape" && drag) { e.preventDefault(); e.stopPropagation(); setDrag(undefined); return; }
        if (pen?.by === "points" && e.key === "Enter") { e.preventDefault(); draw(draft); return; }
        if (pen?.by === "points" && e.key === "Backspace") { e.preventDefault(); setDraft(draft.slice(0, -1)); return; }
        if (e.key === "Delete" && selected.mark !== undefined) {
          const mark = picture.marks.find(m => m.index === selected.mark);
          if (mark && !stale) void edit({ action: "mark_do", index: mark.index, how: "remove", panel: mark.panel, frame: picture.frame }).then(ok => { if (ok) select({ panel: mark.panel }); });
          return;
        }
        if (e.key === "Delete" && selected.panel !== null && !selected.part) {
          const id = selected.panel, host = figure.panels.find(p => p.insets.includes(-id));
          void edit(host ? { action: "inset_do", panel: host.id, inset: -id, how: "remove" } : { action: "panel", panel: id, how: "remove" });
          return;
        }
        const by = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [-1, 0], ArrowDown: [1, 0] }[e.key], panel = panelOf(selected.panel);
        if (!by || !panel || e.ctrlKey || e.metaKey || e.altKey) return;
        e.preventDefault();
        void edit({ action: "place", panel: panel.id, row: panel.cell[0] + by[0], col: panel.cell[1] + by[1] });
      }}>
      <image href={picture.url} width={W} height={H} />
      {!stale && picture.undrawn.map(id => { const b = boxes.get(id), p = panelOf(id); return b && p && <g key={id}><rect className="empty" {...rect(b)} />
        <text x={(b[0] + b[1]) / 2 * W} y={(b[2] + b[3]) / 2 * H} fontSize={W / 60}>{p.letter} · {p.kind}: empty, add to it in Layers</text></g>; })}
      {!stale && freeCells(figure, picture).map(([r, c, b]) => <rect key={`${r},${c}`} className="empty" {...rect(b)} />)}
      {dropped.map((d, i) => <g key={i}><rect className="blank" {...rect(d.to)} />{piece(d.from, d.to)}</g>)}
      {!drag?.moved && outlined.map((b, i) => <rect key={i} className="outline" {...rect(b)} />)}
      {over?.box && <rect className={over.ok ? "target" : "target refused"} {...rect(over.box)} />}
      {drag && lifted && piece(lifted, [lifted[0] + drag.to[0] - drag.from[0], lifted[1] + drag.to[0] - drag.from[0],
        lifted[2] + drag.to[1] - drag.from[1], lifted[3] + drag.to[1] - drag.from[1]], undefined, 0.7)}
      {!stale && !pen && !insetting && picture.limits.map((l, i) => { // (shown under the pointer, and of what is selected)
        const { bounds, at: end } = rangeOf(l), owner = ownerOf(picture, l);
        const [left, right, top, bottom] = l.box;
        return <g key={"limit" + i} className="limit" data-on={owner.panel === selected.panel && owner.bar === selected.bar} data-drawn={l.drawn}>
          <rect data-limit={i} {...rect(l.box)}>
            <title>{`${end ? "Maximum" : "Minimum"}: ${bounds[end]}. Click to type another${l.note && `\n${l.note}`}`}</title></rect>
          {!l.drawn && <text x={(left + right) / 2 * W} y={(top + bottom) / 2 * H} dy=".35em" fontSize={0.65 * Math.min(bottom * H - top * H, W / 40)}>{bounds[end]}</text>}</g>;
      })}
      {picture.marks.map((m, i) => { // (lines through points: grabbed anywhere along them, and by each point once selected)
        if (!m.grips.p0) return null;
        const closed = m.kind === "polygon", picked = m.index === selected.mark && m.panel === selected.panel;
        const moving = drag?.moved && drag.grip?.index === m.index && drag.grip.panel === m.panel;
        const pts = moving ? reshaped(pointsOf(m), drag!.grip!.name, drag!.from, drag!.to) : bent?.mark === m ? bent.pts : pointsOf(m);
        const d = linePath(scaled(pts), m.smooth, closed);
        return <g key={"line" + i}>
          {(picked || moving) && <path className="mark-line" d={d} />}
          <path className="mark-hit" d={d} data-mark={i} data-grip="all"><title>{m.name}</title></path>
          {picked && !moving && bent?.mark !== m && <>
            {middles(pts, m.smooth, closed).map(([n, [x, y]]) => <circle key={"m" + n} className="grip middle" data-mark={i} data-grip={"m" + n} r={W / 220} cx={x * W} cy={y * H}>
              <title>Drag to add a point here</title></circle>)}
            {pts.map(([x, y], n) => <circle key={"p" + n} className="grip" data-mark={i} data-grip={"p" + n} r={W / 150} cx={x * W} cy={y * H}>
              <title>Drag to reshape. Right-click takes this point out</title></circle>)}</>}
        </g>;
      })}
      {pen && draft.length > 0 && <g><path className="mark-line" d={linePath(scaled(draft), pen.kind !== "polygon")} />
        {scaled(draft).map(([x, y], i) => <circle key={i} className="grip" r={W / 180} cx={x} cy={y} />)}</g>}
      {pen && drag?.moved && drag.line && (pen.by === "sketch" ? <path className="mark-line" d={linePath(scaled(drag.line), false)} />
        : pen.kind === "box" || pen.kind === "ellipse" ? (([l, r, t, b]: Box) => pen.kind === "box" ? <rect className="mark-line" {...rect([l, r, t, b])} />
          : <ellipse className="mark-line" cx={(l + r) / 2 * W} cy={(t + b) / 2 * H} rx={(r - l) / 2 * W} ry={(b - t) / 2 * H} />)(boxOf([0, 1, 0, 1], drag.from, drag.to))
          : <path className="mark-line" d={linePath(scaled([drag.from, drag.to]), false)} />)}
      {picture.marks.map((m, i) => m.panel === selected.panel && !m.grips.p0 && Object.entries(m.grips).map(([name, [x, y]]) => {
        const moving = drag?.moved && drag.grip?.index === m.index && drag.grip.panel === m.panel && (drag.grip.name === "all" || drag.grip.name === name);
        return <circle key={i + name} className="grip" data-mark={i} data-grip={name} r={W / 130}
          cx={(x + (moving ? drag!.to[0] - drag!.from[0] : 0)) * W} cy={(y + (moving ? drag!.to[1] - drag!.from[1] : 0)) * H}>
          <title>{`Drag to move this ${m.kind}${name === "all" ? "" : "'s end"}`}</title></circle>;
      }))}
    </svg>
    {!stale && dividers(figure, picture).map(d => <Line key={d.key + d.index + picture.url} d={d}
      set={size => edit({ action: "shares", key: d.key, values: size === undefined ? null : resized(figure.grid![d.key], d.index, size) })} />)}
    {!stale && !drag && freeCells(figure, picture).map(([r, c, b]) => <div key={`${r},${c}`} className="studio-add"
      style={{ left: `${50 * (b[0] + b[1])}%`, top: `${50 * (b[2] + b[3])}%` }}>
      <KindMenu label="+ Panel…" kinds={figure.kinds} pick={kind => void edit({ action: "add", kind, at: [r, c] })} /></div>)}
    {limit && <div className="studio-limit" style={{ left: `${50 * (limit.box[0] + limit.box[1])}%`, top: `${50 * (limit.box[2] + limit.box[3])}%` }}
      onKeyDownCapture={e => { if (e.key === "Escape") e.preventDefault(); /* (closes the box, not the figure) */ }}>
      <Limit autoFocus bounds={rangeOf(limit).bounds} end={rangeOf(limit).at} label={rangeOf(limit).at ? "Maximum" : "Minimum"} close={() => setLimit(undefined)}
        apply={bounds => void edit({ action: "limit", panel: limit.panel, axis: limit.axis, end: limit.end, value: bounds[rangeOf(limit).at], frame: picture.frame })} />
      {limit.note && <small>{limit.note}</small>}</div>}
    {typing && <div className="studio-typing" style={{ left: `${typing.box[0] * 100}%`, right: `${100 - typing.box[1] * 100}%`, top: `${typing.box[2] * 100}%` }}>
      <TitleInput autoFocus text={(typing.panel === null ? figure.suptitle : panelOf(typing.panel)?.title) ?? ""}
        save={text => edit({ action: "title", panel: typing.panel, text })} done={() => setTyping(undefined)} /></div>}
  </div>;
}

/** A line between columns or rows: it follows the pointer, and the figure is redrawn on release. */
function Line({ d, set }: { d: Divider; set: (size?: number) => Promise<boolean> }) {
  const [size, setSize] = useState(d.size), now = useRef(d.size);
  const what = d.key === "widths" ? "columns" : "rows";
  return <DividerBar bar={{ ...d, size, at: d.at + (size - d.size) * d.span / 100 }} label={`Between ${what} ${d.index + 1} and ${d.index + 2}`}
    change={by => { now.current = Math.min(90, Math.max(10, size + by)); setSize(now.current); }} // (by: from the size drawn)
    reset={() => void set()} done={() => {
      if (now.current !== d.size) void set(now.current).then(ok => { if (!ok) { now.current = d.size; setSize(d.size); } });
    }} />;
}
