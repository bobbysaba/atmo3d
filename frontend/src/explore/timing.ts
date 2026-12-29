// Timing records in the v2 log format (atmo3d.core.timing), sent to the service when it
// was started with --timing, so atmo3d bench --report FILE summarizes v2 and v3 alike.

let on = false;

export function enable(yes: boolean) { on = yes; }

export function record(rec: Record<string, unknown>) {
  if (!on) return;
  fetch("api/timing", {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(rec),
  }).catch(() => { /* (timing is best effort) */ });
}

const s = (ms: number) => Math.round(ms) / 1000;

export async function ping() {
  if (!on) return;
  const t0 = performance.now();
  await fetch("api/ping");
  record({ kind: "ping", net: s(performance.now() - t0), browser: 0 });
}

/** The page is up: time to the run's details and to the first map, bytes loaded. */
export function page(build: number) {
  const bytes = (performance.getEntries() as PerformanceResourceTiming[])
    .reduce((n, e) => n + (e.transferSize || 0), 0);
  record({ kind: "page", build: s(build), load: s(performance.now()), bytes, models: 0 });
}

// How long map requests waited in the browser before going out (ms): over HTTP/1.1 it opens at
// most six connections to the service, so further requests queue there.  Since the last update.
let waits: number[] = [];
if (typeof PerformanceObserver !== "undefined") {
  new PerformanceObserver(list => {
    if (!on) return;
    for (const e of list.getEntries() as PerformanceResourceTiming[])
      if (e.name.includes("/api/map") && e.requestStart > 0) waits.push(e.requestStart - e.startTime);
  }).observe({ type: "resource" });
}

/** The longest browser wait of the map requests finished since the last call (ms), and how many. */
export function takeWaits() {
  const most = waits.length ? Math.max(...waits) : 0, n = waits.length;
  waits = [];
  return { most, n };
}

/** One map update.  Times in ms from the request; bytes as received. */
export function mapUpdate(r: {
  mode: string; t: number; field: string; level: string; job: number; read: number; disk_reads: number;
  cached: boolean; draw: number; total: number; bytes: number; superseded: number;
}) {
  // as v2's columns: read and compute in the server's job; echo the rest of the round
  // trip (network both ways, parsing and drawing); browser the drawing alone; queue the
  // longest a map request waited in the browser before going out
  const wait = takeWaits();
  record({
    kind: "view", view: r.mode, t: r.t, field: r.field, level: r.level,
    queue: s(wait.most), requests: wait.n,
    read: r.read, compute: Math.round((r.job - r.read) * 1e4) / 1e4,
    disk_reads: r.disk_reads, cached: r.cached, browser: s(r.draw),
    echo: s(r.total - 1000 * r.job), total: s(r.total), bytes: r.bytes,
    superseded: r.superseded,
  });
}
