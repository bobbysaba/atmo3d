// Application preferences (saved in this browser automatically) and the opt-in
// performance view. File settings (atmo3d's config file) still decide maxpix, cache
// size and workers; nothing here overrides them.
import { useEffect, useState, type ReactNode } from "react";
import { DEMO_WHY, isDemo } from "../shared/api";
import type { SavedLayout } from "./workspace";
import { SPEEDS } from "./latest";
import { CARDS, LAYERS } from "./inspectorCards";

export const FRAME_MIB = [0, 64, 128, 256, 512, 1024];
export type Prefs = {
  frameMiB:number; preview:boolean; holdRange:boolean; sharpen:boolean; inset:boolean;
  speed: number; end: string; interval: number; grid: boolean; side: "left" | "right"; pinned: boolean;
  performance: boolean; layout?: SavedLayout; // (a default arrangement, applied when the map count matches)
  section: string; // the inspector card last open (inspectorCards.ts CARDS)
};
const KEY = "atmo3d.preferences";
export const DEFAULTS: Prefs = { frameMiB:256, preview:false, holdRange:false, sharpen:true, inset:true, speed: 0, end: "stop", interval: 60, grid: true, side: "right", pinned: false, performance: false, section: LAYERS };

export function loadPrefs(storage: Pick<Storage, "getItem"> = localStorage): Prefs {
  try {
    const saved = JSON.parse(storage.getItem(KEY) ?? "{}");
    const p = { ...DEFAULTS, ...saved };
    // Anything damaged falls back to its default, one setting at a time.
    if (!FRAME_MIB.includes(p.frameMiB)) p.frameMiB=DEFAULTS.frameMiB;
    if (!SPEEDS.some(([ms]) => ms === p.speed)) p.speed = DEFAULTS.speed;
    if (!["stop", "loop", "wait"].includes(p.end)) p.end = DEFAULTS.end;
    if (!Number.isInteger(p.interval) || p.interval < 5) p.interval = DEFAULTS.interval;
    if (p.side !== "left" && p.side !== "right") p.side = DEFAULTS.side;
    if (!CARDS.includes(p.section)) p.section = DEFAULTS.section;
    for (const key of ["grid", "pinned", "performance", "preview", "holdRange", "sharpen", "inset"] as const) if (typeof p[key] !== "boolean") p[key] = DEFAULTS[key];
    return p;
  } catch { return { ...DEFAULTS }; }
}

export function savePrefs(p: Prefs, storage: Pick<Storage, "setItem"> = localStorage) {
  storage.setItem(KEY, JSON.stringify(p));
}

/** The last confirmed view of a dataset, offered once at startup. */
export const lastKey = (path: string) => "atmo3d.last:" + path;

type Stats = { cache_used_gb: number; cache_budget_gb: number; cached_fields: number;
  job_memory_gb: number | null; cpus: number; workers: number | null; timing: boolean; requests: number };
export type MapTiming = { job: number; read: number; disk_reads: number; cached: boolean; draw: number; total: number; bytes: number;
  rate?: number };

/** Outputs drawn per second over the recent run of steps (each within 10 s of the last),
 * or undefined with fewer than three. at: performance.now() milliseconds. */
export function stepRate(steps: { at: number }[]) {
  let first = steps.length - 1;
  while (first > 0 && steps[first].at - steps[first - 1].at < 10000) first--;
  const n = steps.length - 1 - first;
  return n >= 2 ? n * 1000 / (steps[steps.length - 1].at - steps[first].at) : undefined;
}

const gb = (x: number | null | undefined) => x == null ? "not measured" : x.toFixed(2) + " GB";

const Row = ({ label, title, children }: { label: string; title?: string; children: ReactNode }) =>
  <div title={title}><dt>{label}</dt><dd>{children}</dd></div>;

export function Performance({ source, last, notice, clearFrames }: { clearFrames:()=>void; source: string; last?: MapTiming; notice: (text: string) => void }) {
  const [stats, setStats] = useState<Stats>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const ctrl=new AbortController();
    const {signal}=ctrl;
    let timer:number;
    async function poll() {
      if(!document.hidden) {
        try {
          const r=await fetch("api/performance",{cache:"no-store",signal});
          if(!r.ok) throw Error(r.statusText);
          const result=await r.json();
          if(!signal.aborted) {setStats(result);setFailed(false);}
        } catch {
          if(!signal.aborted) setFailed(true);
        }
      }
      if(!signal.aborted) timer=window.setTimeout(poll,3000);
    }
    void poll();
    return ()=>{ctrl.abort();clearTimeout(timer);};
  }, [source]);
  async function clear() {
    const r = await fetch("api/cache/clear?" + new URLSearchParams({ source_id: source }), { method: "POST" });
    if (r.ok) setStats(await r.json());
    else notice("Could not clear the cache: " + ((await r.json().catch(() => null))?.detail ?? r.statusText));
  }
  const memory = (performance as unknown as { memory?: { usedJSHeapSize: number } }).memory;
  const ms = (x: number) => x.toFixed(0) + " ms";
  return <details open className="layer-card performance" role="region" aria-label="Performance">
    <summary>Performance</summary><div className="layer">
    <h4>Last map</h4>
    {last ? <dl>
      <Row label="Read" title={last.cached ? "The fields were in the 3D cache" : undefined}>
        {ms(last.read * 1000)} · {last.cached ? "from memory" : `${last.disk_reads} disk ${last.disk_reads === 1 ? "read" : "reads"}`}</Row>
      <Row label="Compute">{ms((last.job - last.read) * 1000)}</Row>
      <Row label="Draw" title="The map's canvas time in this browser">{ms(last.draw)}</Row>
      <Row label="Total">{ms(last.total)}</Row>
      <Row label="Sent">{(last.bytes / 1e6).toFixed(2)} MB</Row>
      {last.rate !== undefined && <Row label="Recent steps">{last.rate.toFixed(2)} outputs/s</Row>}
    </dl> : <small>No map drawn yet.</small>}
    <h4>Memory</h4>
    {failed && <small role="alert">Service statistics unavailable.</small>}
    <dl>
      {stats && <>
        <Row label="3D cache">{stats.cache_used_gb.toFixed(2)} of {gb(stats.cache_budget_gb)} · {stats.cached_fields} {stats.cached_fields === 1 ? "field" : "fields"}</Row>
        <meter min={0} max={stats.cache_budget_gb || 1} value={stats.cache_used_gb} aria-label="3D cache use" />
        <Row label="Job">{gb(stats.job_memory_gb)}</Row>
      </>}
      {memory && <Row label="Browser">{(memory.usedJSHeapSize / 1e6).toFixed(0)} MB</Row>}
    </dl>
    <div className="performance-clear">
      <button onClick={clear} disabled={!stats?.cached_fields || isDemo()} title={isDemo() ? DEMO_WHY : undefined}>Clear 3D cache</button>
      <button title="Forget the maps this browser keeps for playback" onClick={clearFrames}>Clear browser frames</button></div>
    {stats && <><h4>Service</h4><dl>
      <Row label="CPUs">{stats.cpus}</Row>
      <Row label="Readers">{stats.workers ?? "auto"}</Row>
      <Row label="Requests" title="Includes ones waiting for a reader">{stats.requests} in progress</Row>
    </dl></>}
  </div></details>;
}
