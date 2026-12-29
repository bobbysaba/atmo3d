/** Only the newest request may change the display.  next() aborts the request before
 * it and hands out a ticket; ticket.current() turns false as soon as a newer request
 * starts, so an answer that arrives late (or was already being parsed) is dropped.
 * superseded counts requests replaced before they were shown. */
export class Latest {
  private rev = 0;
  private ctl: AbortController | null = null;
  private shown = true;
  superseded = 0;

  next() {
    if (!this.shown) this.superseded++;
    this.ctl?.abort();
    const rev = ++this.rev;
    const ctl = (this.ctl = new AbortController());
    this.shown = false;
    return {
      rev,
      signal: ctl.signal,
      cancel: () => ctl.abort(),
      current: () => !ctl.signal.aborted && rev === this.rev,
      done: () => { if (rev === this.rev) this.shown = true; },
    };
  }

  /** The superseded count since the last call (for one timing record). */
  takeSuperseded() {
    const n = this.superseded;
    this.superseded = 0;
    return n;
  }
}

/** Playback speeds: the least time from one requested output to the next (v2's t_speed
 * targets). Fastest requests the next output as soon as all panels draw. A slow output is
 * held until it draws, so these are minimum intervals, never a promised frame rate. */
export const SPEEDS: [number, string][] = [[0, "Fastest"], [300, "4×"], [600, "2×"], [1200, "1×"], [2400, "0.5×"]];

/** Milliseconds still to wait once an output is on screen, `elapsed` after it was requested. */
export function playDelay(speed: number, elapsed: number) {
  return Math.max(0, speed - elapsed);
}

/** What playback does next. A query is acknowledged only after all its panels draw, so
 * every linked map shows each requested output before the next index is chosen. */
export function playStep(requested: { t: number }, shown: { t: number } | null, count: number, end: string) {
  if (requested !== shown) return "wait";
  if (requested.t + 1 < count) return requested.t + 1;
  if (end === "wait") return "wait";
  return end === "loop" && count > 1 ? 0 : "stop";
}

/** One speculative frame. A different selection drops it before starting new work. */
export class Lookahead<T> {
  private pending?: { key: string; started: number; ctl: AbortController; result: Promise<T> };

  start(key: string, fetch: (signal: AbortSignal) => Promise<T>) {
    this.clear();
    const ctl = new AbortController();
    const started = performance.now();
    const result = fetch(ctl.signal);
    this.pending = {key, started, ctl, result};
    result.catch(() => { if (this.pending?.ctl === ctl) this.clear(); });
  }

  take(key: string, signal: AbortSignal) {
    const job = this.pending;
    if (!job || job.key !== key) { this.clear(); return; }
    this.pending = undefined;
    signal.addEventListener("abort", () => job.ctl.abort(), {once:true});
    return job;
  }

  clear() {
    this.pending?.ctl.abort();
    this.pending = undefined;
  }
}

export function scrubNext(previous: number | undefined, current: number, count: number) {
  if (previous === undefined || Math.abs(current - previous) !== 1) return;
  const next = current + (current - previous);
  if (next >= 0 && next < count) return next;
}

/** The pixels a still map is asked for again at: the screen's own, in steps so that a small
 * resize reuses the reply. `pixels`: the longest canvas side (device px) of each map. */
export function screenPixels(pixels:number[], limit:number, cap=2048) {
  return Math.max(limit,Math.min(cap,Math.ceil(Math.max(0,...pixels)/128)*128));
}

/** Whether a map drawn from every `stride`-th cell (`cells` of them) would gain from `want` pixels. */
export function sharper({cells,stride}:{cells:number;stride:number}, want:number) {
  return stride>1 && Math.ceil(cells*stride/want)<stride;
}

export function playbackPixels(limit:number, preview:boolean, t:number, count:number, end:string) {
  return preview && (t+1<count || end==="loop") ? Math.min(limit,640) : limit;
}
