import { SPEEDS } from "./latest";

type Props = {
  labels: string[]; t: number;
  /** The dataset's label for the time on screen; undefined before the first draw. */
  shown?: string;
  /** The selected time failed to load (not a failed settings change at the shown time). */
  failed: boolean;
  /** Any map request failed: playback waits for Retry or Skip. */
  error: boolean;
  playing: boolean; end: string; speed: number; follow: boolean;
  available: boolean; refreshing: boolean;
  play: () => void; step: (dt: number) => void; seek: (t: number) => void;
  setEnd: (end: string) => void; setSpeed: (ms: number) => void; setFollow: (on: boolean) => void;
  refresh: () => void; retry: () => void; skip: () => void;
};

/** Whether playback can start: something is left to play, and no request has failed. */
export const playable = (t: number, nt: number, end: string, error: boolean) =>
  !error && (end === "wait" || (nt > 1 && !(end === "stop" && t >= nt - 1)));

/** The bottom bar. The slider follows the selection at once; the bold label is the time
 * actually drawn, with the selection beside it while it loads or after it fails. */
export function Timeline(p: Props) {
  const nt = p.labels.length, target = p.labels[p.t];
  const last = p.t >= nt - 1;
  return <div className="bar timeline">
    <button onClick={() => p.step(-1)} aria-label="Previous output">❮</button>
    <button className="play" disabled={p.error || (!p.playing && !playable(p.t, nt, p.end, p.error))}
      onClick={p.play}>
      {p.playing ? p.end === "wait" && last ? "Pause waiting" : "❚❚ Pause" : "▶ Play"}
    </button>
    <button onClick={() => p.step(1)} aria-label="Next output">❯</button>
    <span className="time">
      {p.shown === undefined ? <b>{target + (p.failed ? " failed" : " loading…")}</b> : <b title="Time on screen">{p.shown}</b>}
      {p.shown !== undefined && p.shown !== target && <span className={p.failed ? "failed" : "pending"} role={p.failed ? "alert" : undefined}>
        {" → " + target + (p.failed ? " failed" : "…")}</span>}
    </span>
    <input type="range" min={0} max={nt - 1} value={p.t} aria-label="Output time" aria-valuetext={target}
      onChange={e => p.seek(e.target.valueAsNumber)} />
    <span>{p.t + 1}/{nt}</span>
    {p.failed && <>
      <button className="retry" onClick={p.retry}>Retry {target}</button>
      {!last && <button onClick={p.skip} title={"Leave " + target + " missing and go on to the next output"}>
        Skip to next</button>}
    </>}
    <select aria-label="Playback speed" value={p.speed} onChange={e => p.setSpeed(+e.target.value)}
      title="Least time between outputs. Playback waits for every map to draw, so slow outputs take longer.">
      {SPEEDS.map(([ms, label]) => <option key={ms} value={ms}>{label}</option>)}
    </select>
    <select aria-label="At last output" value={p.end} onChange={e => p.setEnd(e.target.value)}>
      <option value="stop">Stop at end</option><option value="loop">Loop</option>
      <option value="wait">Wait for new outputs</option>
    </select>
    <label><input type="checkbox" checked={p.follow} onChange={e => p.setFollow(e.target.checked)} />Follow latest</label>
    {p.available && <button disabled={p.refreshing} onClick={p.refresh}>New outputs · Refresh</button>}
  </div>;
}
