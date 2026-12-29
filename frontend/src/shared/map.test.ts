import { mapTransfer, type MapData, type Layer } from "./api";
import { describe, expect, it, vi } from "vitest";
import { paneView, uncovered, contourPath, MapCanvas, recolour, labelPoint, cellOf, colours, pixelCells, gridStep, wheelFactor, labelSpots, between, banded, even, cellRect, linear, logValue, midValue } from "./map";

describe("native cells on a stretched grid", () => {
  // faces 0, 1, 3, 7 km: cells 1, 2 and 4 km wide
  const faces = [0, 1, 3, 7];
  it("finds the cell between its faces, not from a mean spacing", () => {
    expect(cellOf(faces, 0.5)).toBe(0);
    expect(cellOf(faces, 2.9)).toBe(1);
    expect(cellOf(faces, 3.0)).toBe(2);
    expect(cellOf(faces, 6.99)).toBe(2);
    expect(cellOf(faces, 7)).toBe(2); // (the last face belongs to the last cell)
    expect(cellOf(faces, -0.01)).toBe(-1);
    expect(cellOf(faces, 7.01)).toBe(-1);
    expect(cellOf(faces, NaN)).toBe(-1);
  });
  it("gives each screen pixel the cell under its centre", () => {
    // 7 pixels across 0..7 km: 1, 2 and 4 pixels for the three cells
    expect(Array.from(pixelCells(faces, 0, 1, 7))).toEqual([0, 1, 1, 2, 2, 2, 2]);
    // rows from the top (descending km)
    expect(Array.from(pixelCells(faces, 7, -1, 7))).toEqual([2, 2, 2, 2, 1, 1, 0]);
  });
});

describe("recolour", () => {
  const fill = (more: object) => ({ kind: "fill", lo: 280, hi: 320, zero: false, values: Float32Array.of(1), ...more }) as Layer;
  const frame = (...layers: Layer[]) => ({ layers }) as MapData;
  it("gives each fill its fixed range without touching the cached frame", () => {
    const contour = { kind: "contour", lo: 0, hi: 1 } as Layer, data = frame(fill({}), contour, fill({ lo: 0, hi: 5 }));
    const next = recolour(data, [undefined, undefined], [undefined, [1, 2]])!;
    expect(next.layers.map(l => [l.lo, l.hi])).toEqual([[280, 320], [0, 1], [1, 2]]);
    expect(next.layers[2].values).toBe(data.layers[2].values);
    expect(data.layers[2].lo).toBe(0);
  });
  it("leaves Auto and palettes cut about 0 to the server", () => {
    expect(recolour(frame(fill({})), [[280, 320]], [undefined])).toBeUndefined();
    const w = frame(fill({ lo: -20, hi: 20, zero: true }));
    expect(recolour(w, [undefined], [[-5, 5]])?.layers[0].hi).toBe(5);
    expect(recolour(w, [undefined], [[-5, 20]])).toBeUndefined();
    expect(recolour(frame(fill({ lo: -5, hi: 20, zero: true })), [[-5, 20]], [[-5, 5]])).toBeUndefined();
  });
});

describe("colours", () => {
  it("maps lo..hi onto the palette and leaves NaN clear", () => {
    const pal = Array.from({ length: 256 }, (_, i) => `#${i.toString(16).padStart(2, "0")}0000`);
    const c = colours(new Float32Array([0, 74.99, 75, NaN, -5]), pal, 0, 75);
    const red = (x: number) => x & 255;
    expect(red(c[0])).toBe(0);
    expect(red(c[1])).toBe(255);
    expect(red(c[2])).toBe(255);
    expect(c[3]).toBe(0);
    expect(red(c[4])).toBe(0);
    expect(c[0] >>> 24).toBe(255);
  });
  it("keeps a palette's transparency (#rrggbbaa)", () => {
    const pal = Array.from({ length: 256 }, (_, i) => (i < 17 ? "#00000000" : "#ff0000"));
    const c = colours(new Float32Array([-36, 10]), pal, 0, 75);
    expect(c[0] >>> 24).toBe(0);
    expect(c[1] >>> 24).toBe(255);
  });
});

it("copies the displayed settings without retaining the map arrays", () => {
  const fill: Layer = { kind: "fill", field: "dbz", label: "Reflectivity", units: "dBZ",
    k: 2, z: 1, lo: 0, hi: 75, values: new Float32Array([10]) };
  const contour: Layer = { ...fill, kind: "contour", field: "w", levels: [-5, 5] };
  const view = { x0: 1, x1: 2, y0: 3, y1: 4 };
  const set={name:"Core",ids:[7,19],matched:20,time:600};
  fill.analysis={expr:"2 * dbz",units:"dBZ",reduce:{op:"max",t0:0,t1:480,every:2}};
  const frame = mapTransfer("run", { t: 3, time: 480, layers: [fill, contour] }, view, undefined, {set,sample:510});
  fill.analysis.reduce!.every=3;
  expect(frame.analysis?.reduce?.every).toBe(2);
  set.ids[0]=99;
  expect(frame.parcels).toEqual({name:"Core",ids:[7,19],selected:600,sample:510});
  fill.k = 9;
  contour.levels!.push(10);
  view.x0 = 0;
  expect(frame.fill).toEqual({ field: "dbz", k: 2, lo: 0, hi: 75 });
  expect(frame.contour?.levels).toEqual([-5, 5]);
  expect(frame.box).toEqual([1, 2, 3, 4]);
});

import {seedBox} from "./map";
it("clips reverse seed drags and ignores zero-area selections",()=>{
  expect(seedBox([4,3],[-8,-6],[-5,5,-4,4])).toEqual([-5,4,-4,3]);
  expect(seedBox([1,2],[1,3],[0,5,0,5])).toBeUndefined();
});

it("uses round kilometre grid intervals across zoom levels",()=>{
  expect([.2,.05,.002,.0001].map(gridStep)).toEqual([20,5,.2,.01]);
});

it("scales pinch deltas and normalizes line and pixel wheel zoom",()=>{
  expect(wheelFactor(-3,0,true)).toBeLessThan(wheelFactor(-3,0,false));
  expect(wheelFactor(-3,0,true)*wheelFactor(3,0,true)).toBeCloseTo(1);
  expect(wheelFactor(1,1,false)).toBe(wheelFactor(16,0,false));
  expect(wheelFactor(1,2,false)).toBeCloseTo(Math.exp(.6));
});

describe("labelSpots", () => {
  it("labels each long enough polyline with its level", () => {
    // level 1: a 10-long line then a 1-long one; level 2.5 (from index 7): one 10-long line
    const x = [0, 5, 10, NaN, 0, 1, NaN, 0, 10], y = [0, 0, 0, NaN, 1, 1, NaN, 2, 2];
    const lines = new Float32Array([...x, ...y]);
    const spots = labelSpots(lines, [[0, 1], [7, 2.5]], a => a, a => a, 5);
    expect(spots).toEqual([[5, 0, "1"], [0, 2, "2.5"]]);
  });
});

describe("filled contours", () => {
  const layer = (values: number[]) => ({ kind: "fill", values: new Float32Array(values), lo: 0, hi: 2,
    palette: Array.from({ length: 256 }, (_, i) => "#" + i.toString(16).padStart(2, "0").repeat(3)) }) as unknown as Layer;
  it("reuses the fill until the view, bands, size or data change", () => {
    vi.stubGlobal("window", {devicePixelRatio: 1});
    try {
      const ctx = {
        createImageData: (w:number,h:number) => ({width:w,height:h,data:new Uint8ClampedArray(w*h*4)}),
        putImageData: vi.fn(),
      };
      const canvas = {clientWidth:2,clientHeight:1,getContext:()=>ctx};
      const map = new MapCanvas(canvas as unknown as HTMLCanvasElement);
      const fill = layer([0,2]);
      const data = {xc:[0.5,1.5],yc:[0.5],xf:[0,1,2],yf:[0,1],layers:[fill]} as unknown as MapData;
      map.bands = 2;
      map.view.x1 = 2;
      const paletteReads = vi.spyOn(fill.palette!, "forEach");
      map.setData(data);
      expect(paletteReads).not.toHaveBeenCalled();
      const pixels = () => {
        map.draw();
        return [...ctx.putImageData.mock.lastCall![0].data].filter((_,i)=>i%4===0);
      };
      expect(pixels()).toEqual([64,192]);
      expect(paletteReads).toHaveBeenCalledTimes(1);
      expect(pixels()).toEqual([64,192]);
      expect(paletteReads).toHaveBeenCalledTimes(1);
      paletteReads.mockRestore();
      map.view.x1 = 1;
      expect(pixels()).toEqual([64,64]);
      map.bands = 4;
      expect(pixels()).toEqual([32,96]);
      canvas.clientWidth = 1;
      expect(pixels()).toEqual([32]);
      map.setData(data, [{layer:layer([2,2]),opacity:1},{layer:layer([NaN,NaN]),opacity:1}]);
      expect(pixels()).toEqual([224]);
      map.colourFills(fill);
      expect(pixels()).toEqual([32]);
    } finally {
      vi.unstubAllGlobals();
    }
  });
  it("finds the centres either side of each pixel, clamped at the ends", () => {
    const { index, frac } = between([0, 1, 3], -1, 1, 5); // pixels at -0.5, 0.5, 1.5, 2.5, 3.5
    expect([...index]).toEqual([0, 0, 1, 1, 1]);
    expect([...frac]).toEqual([0, 0.5, 0.25, 0.75, 1]);
  });
  it("bands the bilinear value and falls back to the nearest cell beside a gap", () => {
    // one row of two cells (0 and 2); four pixels across, two bands
    const cx = new Int32Array([0, 0, 1, 1]), cy = new Int32Array([0]);
    const ax = between([0.5, 1.5], 0, 0.5, 4), ay = between([0.5], 0, 1, 1);
    const shade = (c: number) => c & 255;
    expect([...banded(layer([0, 2]), 2, 2, cx, cy, ax, ay)].map(shade)).toEqual([64, 64, 192, 192]);
    expect([...banded(layer([NaN, 2]), 2, 2, cx, cy, ax, ay)].map(shade)).toEqual([0, 0, 192, 192]);
  });
});

it("scales an image of equal cells to the cells each pixel would look up", () => {
  expect(even([0, 1, 3, 7])).toBe(false);
  const xf = [0, 1, 2, 3, 4, 5], yf = [0, 2, 4, 6], W = 64, H = 48;
  expect(even(xf) && even(yf)).toBe(true);
  for (const v of [{x0:-1,x1:7,y0:-1,y1:8}, {x0:1.3,x1:2.9,y0:0.7,y1:3.1}]) {
    const r = cellRect(xf, yf, v, W, H)!;
    const at = (p: number, a: number, size: number, s: number, n: number) => {
      const f = (p + 0.5 - a) / size;
      return f < 0 || f >= 1 ? -1 : s + Math.floor(f * n);
    };
    expect(Array.from({length:W}, (_, p) => at(p, r.x, r.w, r.sx, r.sw)))
      .toEqual([...pixelCells(xf, v.x0, (v.x1 - v.x0) / W, W)]);
    expect(Array.from({length:H}, (_, p) => at(p, r.y, r.h, r.sy, r.sh)))
      .toEqual([...pixelCells(yf, v.y1, -(v.y1 - v.y0) / H, H)].map(j => j < 0 ? -1 : 2 - j)); // (north up)
  }
  expect(cellRect(xf, yf, {x0:6,x1:7,y0:0,y1:1}, W, H)).toBeUndefined();
});

it("transfers the confirmed comparison or ensemble without inactive probability windows", () => {
  const fill: Layer = {kind:"fill", field:"w", label:"W", units:"%", k:1, z:1, lo:0, hi:100,
    values:new Float32Array([50])};
  const transfer = (shown: Parameters<typeof mapTransfer>[6]) =>
    mapTransfer("A", {t:1,time:60,layers:[fill]}, {x0:0,x1:2,y0:0,y1:2}, undefined, undefined, [], shown);
  const run = {source:"B"} as import("./api").RunInfo;
  expect(transfer({comparison:{run,t:0,percent:true}}).comparison).toMatchObject({source:"B",t:0,percent:true});
  const ensemble = {id:"g", folders:["B"], stat:"mean", minimum:1, minimumPercent:75, above:false,
    threshold:5, percentile:80, spatial:"circle" as const, radius:2, minutes:10, events:[1,0]};
  const frame = transfer({ensemble});
  expect(frame.ensemble?.radius).toBeUndefined();
  expect(frame.ensemble?.minutes).toBeUndefined();
  expect(transfer({ensemble:{...ensemble,stat:"prob"}}).ensemble).toMatchObject({
    stat:"prob",threshold:5,above:false,minimum_percent:75,radius:2,minutes:10});
  ensemble.folders.pop();
  ensemble.events.pop();
  expect(frame.ensemble).toMatchObject({folders:["B"],events:[1,0]});
});

it("anchors map labels to grid coordinates and the displayed output",()=>{
  const label={x:5,y:2,text:"Inflow"};
  const view={x0:0,x1:10,y0:0,y1:8};
  expect(labelPoint(label,view,5)).toEqual({x:0.5,y:0.75});
  expect(labelPoint({...label,t:0},{...view,x0:5},0)).toEqual({x:0,y:0.75});
  expect(labelPoint({...label,t:0},view,1)).toBeUndefined();
  expect(labelPoint(label,{...view,x0:6},0)).toBeUndefined();
});

it("reuses contour paths across styles and restores the map when labels disappear", () => {
  const stroke = vi.fn(), drawImage = vi.fn(), moveTo = vi.fn();
  const ctx = {stroke,drawImage,fillRect:vi.fn(),setLineDash:vi.fn(),save:vi.fn(),restore:vi.fn(),scale:vi.fn()};
  vi.stubGlobal("window",{devicePixelRatio:1});
  vi.stubGlobal("Path2D",class { moveTo=moveTo; lineTo=vi.fn(); });
  vi.stubGlobal("document",{createElement:()=>({getContext:()=>({drawImage:vi.fn()})})});
  try {
    const map = new MapCanvas({clientWidth:10,clientHeight:10,getContext:()=>ctx} as unknown as HTMLCanvasElement);
    map.setData({xc:[0],yc:[0],xf:[0,1],yf:[0,1],layers:[
      {kind:"contour",pos:new Float32Array([0,1,NaN,0,1,0,1,NaN,1,0])}
    ]} as unknown as MapData);
    map.draw();
    expect(moveTo).toHaveBeenCalledTimes(2);
    map.contourStyles=[{lw:3,color:"red",clabel:false,neg_dashed:false}];
    map.labels=[{x:5,y:5,text:"outside"}];
    map.draw();
    expect(stroke.mock.calls[2][0]).toBe(stroke.mock.calls[0][0]);
    map.labels=[];
    map.drawOverlays();
    expect(drawImage).toHaveBeenCalledTimes(1);
    expect(stroke).toHaveBeenCalledTimes(4);
    map.view.x0=-1;
    map.draw();
    expect(stroke.mock.calls[4][0]).not.toBe(stroke.mock.calls[0][0]);
  } finally {
    vi.unstubAllGlobals();
  }
});

it("simplifies subpixel bends but keeps gaps, turns and detail after zooming",()=>{
  const moveTo=vi.fn(),lineTo=vi.fn();
  vi.stubGlobal("Path2D",class { moveTo=moveTo; lineTo=lineTo; });
  try {
    const lines=Float32Array.of(0,1,2,NaN,3,4,3, 0,.25,0,NaN,0,1,0);
    const view={x0:0,x1:5,y0:-1,y1:1};
    contourPath(lines,view,1,1);
    expect(moveTo.mock.calls).toEqual([[0,1],[3,1]]);
    expect(lineTo.mock.calls).toEqual([[2,1],[4,0],[3,1]]);
    lineTo.mockClear();
    contourPath(lines,view,2,2);
    expect(lineTo.mock.calls[0]).toEqual([2,1.5]);
  } finally { vi.unstubAllGlobals(); }
});

it("draws the gridlines 1 px wide whatever was drawn before them",()=>{
  const widths:number[]=[];
  const ctx={lineWidth:3,save:vi.fn(),restore:vi.fn(),scale:vi.fn(),beginPath:vi.fn(),moveTo:vi.fn(),lineTo:vi.fn(),fillText:vi.fn(),
    fillRect:vi.fn(),stroke(){ widths.push(this.lineWidth); }};
  vi.stubGlobal("window",{devicePixelRatio:1});
  try {
    const map=new MapCanvas({clientWidth:100,clientHeight:100,getContext:()=>ctx} as unknown as HTMLCanvasElement);
    map.view={x0:0,x1:10,y0:0,y1:10};
    (map as unknown as {drawGrid(extent:number[]):void}).drawGrid([0,10,0,10]);
    expect(widths).toEqual([1]);
  } finally { vi.unstubAllGlobals(); }
});

it("keeps crossing parcel trails, skips offscreen heads and invalidates paths on pan",()=>{
  const moveTo=vi.fn(),arc=vi.fn();
  const ctx={arc,save:vi.fn(),restore:vi.fn(),stroke:vi.fn(),fill:vi.fn(),fillRect:vi.fn(),beginPath:vi.fn(),drawImage:vi.fn()};
  vi.stubGlobal("window",{devicePixelRatio:1});
  vi.stubGlobal("Path2D",class { moveTo=moveTo; lineTo=vi.fn(); });
  vi.stubGlobal("document",{createElement:()=>({getContext:()=>ctx})});
  try {
    const map=new MapCanvas({clientWidth:100,clientHeight:100,getContext:()=>ctx} as unknown as HTMLCanvasElement);
    map.parcels={lines:Float32Array.of(-1,.5,0,2,.5,0, 2,.5,0,3,.5,0),heads:Float32Array.of(2,.5,0),
      trails:Uint8Array.of(0,1),dots:Uint8Array.of(1),agl:false};
    map.draw();
    map.drawOverlays();
    expect(moveTo).toHaveBeenCalledTimes(1);
    expect(arc).not.toHaveBeenCalled();
    map.view={x0:1.5,x1:2.5,y0:0,y1:1};
    map.draw();
    expect(moveTo).toHaveBeenCalledTimes(3);
    expect(arc).toHaveBeenCalledTimes(1);
    map.clear();
    expect(map.parcels).toBeUndefined();
    map.draw();
    expect(arc).toHaveBeenCalledTimes(1);
  } finally { vi.unstubAllGlobals(); }
});

it("leaves drawing to Canvas2D when WebGL2 is unavailable", async () => {
  const {createRaster} = await import("./raster");
  vi.stubGlobal("WebGL2RenderingContext",class {});
  const getContext = vi.fn(() => null);
  vi.stubGlobal("document", {createElement: () => ({getContext})});
  try {
    expect(createRaster()).toBeNull();
    expect(getContext).toHaveBeenCalledWith("webgl2", expect.anything());
  } finally { vi.unstubAllGlobals(); }
});

import { useVectors, segments, parcelInstances } from "./vectors";
import type { Paths } from "./parcelData";

it("keeps gaps between GPU contour segments", () => {
  const lines = new Float32Array([0,1,NaN,2,3, 10,11,NaN,12,13]);
  expect([...segments(lines,1,1)]).toEqual([0,10,1,11,0, 2,12,3,13,0]);
});

it("paints GPU trails by height band before outlined heads", () => {
  const data = parcelInstances({
    lines:new Float32Array([1,2,3,4,5,6, 7,8,9,10,11,12]),
    trails:new Uint8Array([1,0]), heads:new Float32Array([4,5,6]), dots:new Uint8Array([1]), agl:false,
  } as Paths);
  expect([...data]).toEqual([7,8,10,11,0x6435ad, 1,2,4,5,0x3264de, 4,5,4,5,-0x3264de]);
});

it("selects vector rendering by workload and respects explicit overrides", () => {
  expect(useVectors("contour",53675,null)).toBe(false);
  expect(useVectors("contour",107878,null)).toBe(true);
  expect(useVectors("parcels",4095,null)).toBe(false);
  expect(useVectors("parcels",4096,null)).toBe(true);
  expect(useVectors("contour",107878,"0")).toBe(false);
  expect(useVectors("contour",500,"1")).toBe(true);
});

describe("linked panes of different shapes", () => {
  const extent = [-50, 50, -40, 60], fit = (W: number, H: number) => { // (App's Fit)
    const w = Math.max(100, 100 * W / H), h = w * H / W;
    return { x0: -w / 2, x1: w / 2, y0: 10 - h / 2, y1: 10 + h / 2 };
  };
  const shape = (v: { x0: number; x1: number; y0: number; y1: number }) => (v.x1 - v.x0) / (v.y1 - v.y0);
  it("keeps the window itself in a pane of the same shape", () => {
    const v = { x0: 3, x1: 13, y0: 5, y1: 10 };
    expect(paneView(v, 400, 200, extent)).toBe(v);
  });
  it("keeps cells square, the centre, and the whole window in view", () => {
    const v = { x0: 0, x1: 20, y0: 0, y1: 10 }, w = paneView(v, 200, 400, extent);
    expect(shape(w)).toBeCloseTo(.5);
    expect([w.x0, w.x1, w.y0 + w.y1]).toEqual([0, 20, 10]);
  });
  it("shows the domain at Fit in every pane, however wide map 1 is", () => {
    const w = paneView(fit(900, 150), 300, 600, extent), f = fit(300, 600);
    for (const k of ["x0", "x1", "y0", "y1"] as const) expect(w[k]).toBeCloseTo(f[k]);
  });
  it("finds cells a reply left out, but not the space beyond the domain", () => {
    const row = (a: number, b: number) => Float32Array.from({ length: b - a + 1 }, (_, i) => a + i);
    const d = { xf: row(-10, 10), yf: row(0, 20) }, e: [number, number, number, number] = [-50, 50, -40, 60];
    expect(uncovered(d, { x0: -11, x1: 11, y0: 0, y1: 20 }, e)).toBe(false);
    expect(uncovered(d, { x0: -30, x1: 10, y0: 0, y1: 20 }, e)).toBe(true);
    expect(uncovered({ xf: row(-50, 50), yf: row(-40, 60) }, { x0: -90, x1: 90, y0: -90, y1: 90 }, e)).toBe(false);
  });
});

describe("log colours", () => {
  const values = Float32Array.of(-1, 0, 1, 10, 100, NaN);
  it("puts decades evenly along the palette and leaves values without a log clear", () => {
    const f = linear({ values, lo: 1, hi: 100, log: 0 });
    expect([f.lo, f.hi]).toEqual([0, 2]);
    expect(Array.from(f.values)).toEqual([NaN, NaN, 0, 1, 2, NaN]);
    expect(linear({ values, lo: 1, hi: 100, log: 0 }).values).toBe(f.values); // (no second GPU upload)
    expect(values[4]).toBe(100);
  });
  it("is symmetric about 0, linear within linthresh (core/logscale.py symlog)", () => {
    expect([-100, -0.05, 0, 0.1, 1].map(v => +logValue(v, 0.1).toFixed(9))).toEqual([-4, -0.5, 0, 1, 2]);
  });
  it("leaves a linear fill as it is", () => {
    const f = { values, lo: 0, hi: 1 };
    expect(linear(f)).toBe(f);
  });
  it("labels the middle of the scale", () => {
    expect(midValue(0, 10)).toBe(5);
    expect(midValue(1, 100, 0)).toBeCloseTo(10);
    expect(midValue(-100, 100, 0.1)).toBe(0);
  });
  it("needs the service for a new range", () => {
    const l = { kind: "fill", lo: 1, hi: 100, log: 0, zero: false, values } as unknown as Layer;
    expect(recolour({ layers: [l] } as unknown as MapData, [undefined], [[1, 10]])).toBeUndefined();
  });
});
