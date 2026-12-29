import { describe, expect, it, vi } from "vitest";
import { Latest, Lookahead, screenPixels, sharper, playbackPixels, playDelay, playStep, scrubNext } from "./latest";
import { FrameCache, type MapData, subscribe, parseMap, unpack } from "../shared/api";

function deferred<T>() {
  let resolve!: (v: T) => void;
  const p = new Promise<T>((r) => (resolve = r));
  return { p, resolve };
}

describe("Latest", () => {
  it("drops an answer that arrives after a newer selection", async () => {
    const latest = new Latest();
    const shown: string[] = [];
    const show = async (ticket: ReturnType<Latest["next"]>, answer: Promise<string>) => {
      const v = await answer;
      if (ticket.current()) { shown.push(v); ticket.done(); }
    };
    const slow = deferred<string>(), fast = deferred<string>();
    const a = latest.next();
    const first = show(a, slow.p); // level 5 asked first ...
    const b = latest.next();
    const second = show(b, fast.p); // ... then level 6
    expect(a.signal.aborted).toBe(true);
    fast.resolve("level 6");
    await second;
    slow.resolve("level 5"); // (the server answered anyway, late)
    await first;
    expect(shown).toEqual(["level 6"]);
    expect(latest.takeSuperseded()).toBe(1);
  });

  it("counts nothing when each answer is shown before the next request", () => {
    const latest = new Latest();
    latest.next().done();
    latest.next().done();
    expect(latest.takeSuperseded()).toBe(0);
  });
});

describe("parseMap", () => {
  it("reads the header and the float32 arrays after it", () => {
    const head = JSON.stringify({
      version: 1, source: "run", session: "tab", rev: 2, t: 1, time: 60, time_label: "0:01:00",
      window: { i0: 0, i1: 2, j0: 0, j1: 1, stride: 1 },
      server: { compute: 0, cached: true },
      pair:{t:0,time:0,time_label:"start",label:"Reflectivity",units:"dBZ",lo:-5,hi:80},
      layers: [{ kind: "fill", field: "dbz", label: "Reflectivity", units: "dBZ", k: 0,
                 z: 0.05, lo: 0, hi: 75 }, { kind: "contour", digits: 5 }],
      arrays: [
        { name: "xc", offset: 0, shape: [2] }, { name: "yc", offset: 2, shape: [1] },
        { name: "xf", offset: 3, shape: [3] }, { name: "yf", offset: 6, shape: [2] },
        { name: "fill:values", offset: 8, shape: [1, 2] },
        { name: "pair:a", offset: 10, shape: [1, 2] },
        { name: "pair:b", offset: 12, shape: [1, 2] },
        { name: "contour:values", offset: 14, shape: [1, 2], digits: 5 },
      ],
    });
    const hb = new TextEncoder().encode(head + " ".repeat((4 - ((4 + head.length) % 4)) % 4));
    const vals = new Float32Array([0, 1, 0, -0.5, 0.5, 1.5, -1, 1, 10, NaN, 20, NaN, 10, 0]);
    const buf = new ArrayBuffer(4 + hb.length + vals.byteLength + 4);
    new DataView(buf).setUint32(0, hb.length, true);
    new Uint8Array(buf, 4).set(hb);
    new Float32Array(buf, 4 + hb.length).set(vals);
    new Int16Array(buf, buf.byteLength - 4).set([-351, -32768]);
    expect(() => parseMap(buf, "old", "tab", 2, 1)).toThrow(/does not match/);
    expect(() => parseMap(buf, "run", "tab", 3, 1)).toThrow(/does not match/);
    const m = parseMap(buf, "run", "tab", 2, 1);
    expect(m.pair?.t).toBe(0);
    expect(m.pair?.a.values[0]).toBe(20);
    expect(m.pair?.b.values[1]).toBe(0);
    expect(m.pair?.b.lo).toBe(-5);
    expect(m.layers[1].values[0].toFixed(5)).toBe("-0.00351");
    expect(Number.isNaN(m.layers[1].values[1])).toBe(true);
    expect(Array.from(m.xf)).toEqual([-0.5, 0.5, 1.5]);
    expect(m.layers[0].values[0]).toBe(10);
    expect(Number.isNaN(m.layers[0].values[1])).toBe(true);
  });
});

it("waits for the exact linked selection, then follows the end mode", () => {
  const request = { t: 1, ck: 7 };
  expect(playStep(request, null, 3, "stop")).toBe("wait");
  expect(playStep(request, { ...request }, 3, "stop")).toBe("wait"); // a panel still drawing
  expect(playStep(request, request, 3, "stop")).toBe(2);
  for (const [end, after] of [["stop", "stop"], ["loop", 0], ["wait", "wait"]] as const)
    expect(playStep(request, request, 2, end)).toBe(after);
});

it("stops a single output instead of looping on itself", () => {
  const only = { t: 0 };
  expect(playStep(only, only, 1, "loop")).toBe("stop");
  expect(playStep(only, only, 1, "wait")).toBe("wait");
});

it("adds no delay at Fastest and counts timed speeds from the request", () => {
  expect(playDelay(0, 5)).toBe(0);
  expect(playDelay(0, 5000)).toBe(0);
  expect(playDelay(1200, 200)).toBe(1000);
  expect(playDelay(2400, 200)).toBe(2200); // a slower speed chosen while waiting
  expect(playDelay(300, 900)).toBe(0); // a slow output is never followed by an extra wait
});

it("plays every output in order when one linked map is slow", () => {
  // Simulated: the step is chosen only after both maps confirm the same query.
  let q = { t: 0 }, shown: { t: number } | null = null;
  const seen: number[] = [];
  for (let tick = 0; tick < 12; tick++) {
    const slowDone = tick % 3 === 2; // the second map answers every third tick
    if (shown !== q && slowDone) { shown = q; seen.push(q.t); }
    const next = playStep(q, shown, 4, "stop");
    if (next === "stop") break;
    if (next !== "wait") q = { t: next };
  }
  expect(seen).toEqual([0, 1, 2, 3]);
});

it("ignores a request cancelled when the panel closes", () => {
  const ticket = new Latest().next();
  ticket.cancel();
  expect(ticket.signal.aborted).toBe(true);
  expect(ticket.current()).toBe(false);
});

it("reconnects after a disconnect and stops retrying on cleanup", () => {
  vi.useFakeTimers();
  const sockets: WebSocket[] = [];
  class Socket {
    constructor() { sockets.push(this as unknown as WebSocket); }
    close() {}
  }
  vi.stubGlobal("window", globalThis);
  vi.stubGlobal("WebSocket", Socket);
  try {
    const disconnected = vi.fn();
    const stop = subscribe(new URL("ws://localhost"), vi.fn(), disconnected);
    sockets[0].onclose!({} as CloseEvent);
    expect(disconnected).toHaveBeenCalledOnce();
    vi.advanceTimersByTime(1000);
    expect(sockets).toHaveLength(2);
    sockets[1].onclose!({} as CloseEvent);
    stop();
    vi.advanceTimersByTime(30000);
    expect(sockets).toHaveLength(2);
  } finally {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});

it("adopts only the predicted frame and forwards cancellation", async () => {
  const ahead = new Lookahead<AbortSignal>();
  const ticket = new AbortController();
  let discarded!: AbortSignal;
  ahead.start("old", async signal => discarded = signal);
  expect(ahead.take("changed", ticket.signal)).toBeUndefined();
  expect(discarded.aborted).toBe(true);
  ahead.start("next", async signal => signal);
  const job = ahead.take("next", ticket.signal);
  expect(job?.started).toBeLessThanOrEqual(performance.now());
  const adopted = await job?.result;
  expect(adopted?.aborted).toBe(false);
  ticket.abort();
  expect(adopted?.aborted).toBe(true);
});

it("clearing old linked panel predictions keeps adopted requests alive", async () => {
  const panels = [new Lookahead<AbortSignal>(), new Lookahead<AbortSignal>()];
  const signals: AbortSignal[] = [];
  for (const panel of panels) panel.start("frame", async signal => {
    signals.push(signal);
    return signal;
  });
  const ticket = new AbortController();
  const adopted = panels[0].take("frame", ticket.signal);
  for (const panel of panels) panel.clear();
  expect((await adopted?.result)?.aborted).toBe(false);
  expect(signals[1].aborted).toBe(true);
  ticket.abort();
  expect(signals[0].aborted).toBe(true);
});

it("predicts one adjacent manual step in either direction without wrapping", () => {
  expect(scrubNext(1,2,5)).toBe(3);
  expect(scrubNext(3,2,5)).toBe(1);
  for(const [from,to] of [[undefined,1],[2,2],[0,3],[1,0],[3,4]])
    expect(scrubNext(from,to!,5)).toBeUndefined();
});

it("unpacks shuffled floats and scaled integers alongside plain arrays",()=>{
  const header=JSON.stringify({version:1,source:"run",arrays:[
    {name:"a",offset:0,shape:[2],shuffled:true},
    {name:"b",offset:2,shape:[2],digits:1,shuffled:true},
    {name:"c",offset:3,shape:[1]}]});
  const n=4*Math.ceil(header.length/4),buf=new ArrayBuffer(4+n+16);
  new DataView(buf).setUint32(0,n,true);
  new Uint8Array(buf,4,n).set(new TextEncoder().encode(header.padEnd(n)));
  new Uint8Array(buf,4+n).set([0,0,0,0,128,32,63,192, 15,0,0,128, 0,0,0,64]);
  const {arr}=unpack(buf);
  expect([...arr.a]).toEqual([1,-2.5]);
  expect([...arr.b]).toEqual([1.5,NaN]);
  expect([...arr.c]).toEqual([2]);
  expect(arr.c.buffer).not.toBe(buf);
});

it("evicts the least recently used frame within a shared byte budget",()=>{
  const cache=new FrameCache(10);
  const frame=(t:number)=>({t} as MapData);
  cache.put("map",frame(1),4);
  cache.put("scene",frame(2),6);
  expect(cache.get("map")?.t).toBe(1);
  cache.put("next",frame(3),5);
  expect(cache.get("scene")).toBeUndefined();
  cache.put("large",frame(4),11);
  expect(cache.get("large")).toBeUndefined();
  expect(cache.get("map")?.t).toBe(1);
  expect(cache.get("next")?.t).toBe(3);
});

it("reconstructs shuffled delta words across signed wraparound",()=>{
  const head=JSON.stringify({version:1,source:"run",arrays:[
    {name:"a",offset:0,shape:[3],shuffled:true,delta:true},
    {name:"b",offset:3,shape:[4],digits:0,shuffled:true,delta:true}]});
  const n=Math.ceil(head.length/4)*4,buf=new ArrayBuffer(4+n+20);
  new DataView(buf).setUint32(0,n,true);
  new Uint8Array(buf,4,n).set(new TextEncoder().encode(head.padEnd(n)));
  new Uint8Array(buf,4+n).set([0,0,0,0,0,0,128,128,0,63,64,128, 255,1,1,255,127,0,0,127]);
  const {arr}=unpack(buf);
  expect([...arr.a]).toEqual([1,-0,0]);
  expect([...arr.b]).toEqual([32767,NaN,-32767,0]);
});

it("restores map resolution on pause or the last non-looping output",()=>{
  expect(playbackPixels(1280,true,8,10,"stop")).toBe(640);
  expect(playbackPixels(1280,false,8,10,"stop")).toBe(1280);
  expect(playbackPixels(1280,true,9,10,"wait")).toBe(1280);
  expect(playbackPixels(1280,true,9,10,"loop")).toBe(640);
  expect(playbackPixels(400,true,0,10,"stop")).toBe(400);
});

it("asks for screen pixels only where thinned cells would gain",()=>{
  expect(screenPixels([700,1500],900)).toBe(1536);
  expect(screenPixels([4000],900)).toBe(2048);
  expect(screenPixels([],900)).toBe(900);
  expect(sharper({cells:640,stride:2},1536)).toBe(true);
  expect(sharper({cells:900,stride:1},1536)).toBe(false);
  expect(sharper({cells:1500,stride:2},1536)).toBe(false); // (3000 cells still need every second one)
});
