import { createRaster, gpuMode } from "./raster";
import { useVectors, chord, vectorRenderer, segments, parcelInstances } from "./vectors";
let raster: ReturnType<typeof createRaster> | undefined;
import { heights, type Paths } from "./parcelData";
import { drawWind } from "./wind";
import { drawGeography, type GeoContext, type GeoStyle } from "./geoContext";
import { CONTOUR_STYLE, type ContourStyle, type Wind } from "./api";
// The map: a fill drawn cell by cell and contour lines, on a 2D canvas (no GPU needed).
// Cells sit between their faces (xf, yf), whatever the spacing: each screen column and
// row finds its cell by binary search over the faces, so a stretched grid draws where
// it is.  Colours are worked out once per update; a pan or zoom only re-indexes them.
import type { Bounds, Layer, MapData } from "./api";

export type MapLabel = {x:number;y:number;text:string;t?:number;group?:"B"};

export type View = { x0: number; x1: number; y0: number; y1: number };

export function labelPoint(label:MapLabel,v:View,t:number) {
  if(label.t!==undefined && label.t!==t) return;
  const x=(label.x-v.x0)/(v.x1-v.x0),y=(v.y1-label.y)/(v.y1-v.y0);
  if(x>=0 && x<=1 && y>=0 && y<=1) return {x,y};
}

/** Window v (square cells in the pane it came from) for a W by H pane: the same centre, square
 * cells, and the part of v that can hold data (at most the extent's size) in full.  A pane of
 * the same shape gets v itself. */
export function paneView(v: View, W: number, H: number, extent: ArrayLike<number>): View {
  const a = v.x1 - v.x0, b = v.y1 - v.y0;
  if (!(W > 0 && H > 0 && a > 0 && b > 0) || Math.abs(a * H / (b * W) - 1) < 1e-6) return v;
  const dx = Math.min(a, extent[1] - extent[0]), dy = Math.min(b, extent[3] - extent[2]);
  const s = Math.max(dx / W, dy / H) * Math.min(a / dx, b / dy) / 2; // (half a pane pixel, km)
  const x = (v.x0 + v.x1) / 2, y = (v.y0 + v.y1) / 2;
  return { x0: x - s * W, x1: x + s * W, y0: y - s * H, y1: y + s * H };
}

/** Does this reply lack cells that window v shows (inside the extent, to two of its cells)? */
export function uncovered(d: Pick<MapData, "xf" | "yf">, v: View, [x0, x1, y0, y1]: [number, number, number, number]) {
  const nx = d.xf.length - 1, ny = d.yf.length - 1;
  const mx = 2 * (d.xf[nx] - d.xf[0]) / nx, my = 2 * (d.yf[ny] - d.yf[0]) / ny;
  return Math.max(v.x0, x0) < d.xf[0] - mx || Math.min(v.x1, x1) > d.xf[nx] + mx ||
    Math.max(v.y0, y0) < d.yf[0] - my || Math.min(v.y1, y1) > d.yf[ny] + my;
}

const BACKGROUND = 0xff2b1c10; // (ABGR, as the canvas's bytes read little-endian)

// Chromium sends trackpad pinches as small Ctrl-wheel deltas.
export function wheelFactor(delta:number,mode:number,pinch:boolean) {
  const pixels=delta*(mode===1?16:mode===2?400:1);
  return Math.exp(Math.max(-.6,Math.min(.6,pixels*(pinch ? .01 : .0015))));
}

/** The index i with e[i] <= x < e[i+1], or -1 outside (faces ascending). */
export function cellOf(e: ArrayLike<number>, x: number): number {
  const n = e.length - 1;
  if (!(x >= e[0] && x <= e[n])) return -1;
  let lo = 0, hi = n;
  while (hi - lo > 1) {
    const m = (lo + hi) >> 1;
    if (e[m] <= x) lo = m; else hi = m;
  }
  return lo;
}

/** Each cell's colour (ABGR uint32; 0 for no value): palette of 256 between lo and hi.
 * Palette entries are #rrggbb or #rrggbbaa (reflectivity is clear below 5 dBZ). */
function lookup(palette: string[]) {
  const lut = new Uint32Array(256);
  palette.forEach((c, i) => {
    const n = parseInt(c.slice(1, 7), 16), a = c.length >= 9 ? parseInt(c.slice(7, 9), 16) : 255;
    lut[i] = ((a << 24) | ((n & 255) << 16) | (n & 0xff00) | ((n >> 16) & 255)) >>> 0;
  });
  return lut;
}

/** v on a log colour scale (core/logscale.py): log 0 is plain log10, else symmetric with this linthresh. */
export function logValue(v: number, log: number) {
  if (!log) return v > 0 ? Math.log10(v) : NaN;
  const m = Math.abs(v) / log;
  return Math.sign(v) * (m <= 1 ? m : 1 + Math.log10(m));
}

/** The value halfway along a fill's colour scale. */
export function midValue(lo: number, hi: number, log?: number) {
  if (log === undefined) return (lo + hi) / 2;
  const t = (logValue(lo, log) + logValue(hi, log)) / 2, m = Math.abs(t);
  return log ? Math.sign(t) * log * (m <= 1 ? m : 10 ** (m - 1)) : 10 ** t;
}

type Scaled = { values: Float32Array; lo: number | null; hi: number | null; log?: number };
const logged = new WeakMap<Float32Array, { log: number; values: Float32Array }>();
/** A fill whose values and range are linear in colour: itself, or a log one's converted (kept, so a
 * redraw or a GPU upload is not repeated). For drawing only: hover and limits use the fill's own. */
export function linear<T extends Scaled>(layer: T): T {
  const { values, lo, hi, log } = layer;
  if (log === undefined || lo === null || hi === null) return layer;
  let kept = logged.get(values);
  if (kept?.log !== log) logged.set(values, kept = { log, values: values.map(v => logValue(v, log)) });
  return { ...layer, values: kept.values, lo: logValue(lo, log), hi: logValue(hi, log) };
}

export function colours(values: Float32Array, palette: string[], lo: number, hi: number) {
  const lut = lookup(palette);
  const out = new Uint32Array(values.length), k = 256 / (hi - lo || 1);
  for (let i = 0; i < values.length; i++) {
    const v = values[i];
    if (v !== v) continue; // (NaN: no value, left clear)
    out[i] = lut[Math.min(255, Math.max(0, Math.floor((v - lo) * k)))];
  }
  return out;
}

/** For each of n screen pixels from a0 by step da: its cell along faces e, or -1. */
export function pixelCells(e: ArrayLike<number>, a0: number, da: number, n: number) {
  const out = new Int32Array(n);
  for (let p = 0; p < n; p++) out[p] = cellOf(e, a0 + (p + 0.5) * da);
  return out;
}

/** Are all cells between these faces the same width (to a hundredth of a cell)? */
export function even(e: ArrayLike<number>) {
  const n = e.length - 1, d = (e[n] - e[0]) / n;
  if (!(d > 0)) return false;
  for (let i = 1; i < n; i++) if (Math.abs(e[i] - e[0] - i * d) > .01 * d) return false;
  return true;
}

/** The cells of an even grid in view: their rectangle in an image of all cells (north up)
 * and where it goes on a W by H canvas.  Only cells in view, so a deep zoom stays exact. */
export function cellRect(xf: ArrayLike<number>, yf: ArrayLike<number>, v: View, W: number, H: number) {
  const nx = xf.length - 1, ny = yf.length - 1;
  const dx = (xf[nx] - xf[0]) / nx, dy = (yf[ny] - yf[0]) / ny;
  const i0 = Math.max(0, Math.floor((v.x0 - xf[0]) / dx)), i1 = Math.min(nx, Math.ceil((v.x1 - xf[0]) / dx));
  const j0 = Math.max(0, Math.floor((v.y0 - yf[0]) / dy)), j1 = Math.min(ny, Math.ceil((v.y1 - yf[0]) / dy));
  if (i0 >= i1 || j0 >= j1) return;
  const kx = W / (v.x1 - v.x0), ky = H / (v.y1 - v.y0);
  return { sx: i0, sy: ny - j1, sw: i1 - i0, sh: j1 - j0,
    x: (xf[0] + i0 * dx - v.x0) * kx, y: (v.y1 - yf[0] - j1 * dy) * ky, w: (i1 - i0) * dx * kx, h: (j1 - j0) * dy * ky };
}

/** For each of n screen pixels from a0 by step da: the cell centre c[i] at or below it
 * and its fraction of the way to c[i + 1] (clamped to the end centres). */
export function between(c: ArrayLike<number>, a0: number, da: number, n: number) {
  const index = new Int32Array(n), frac = new Float32Array(n), last = c.length - 1;
  for (let p = 0; p < n; p++) {
    const x = a0 + (p + 0.5) * da;
    const i = last < 1 ? 0 : x <= c[0] ? 0 : x >= c[last] ? last - 1 : cellOf(c, x);
    index[p] = i;
    frac[p] = last < 1 ? 0 : Math.min(1, Math.max(0, (x - c[i]) / (c[i + 1] - c[i])));
  }
  return { index, frac };
}

/** A fill as filled contours on the screen: the value between cell centres (bilinear),
 * put in one of `bands` equal bands from lo to hi (open ends, as v2's contourf) and
 * coloured at the band's middle.  Next to a missing cell the nearest cell's value is used.
 * cells: pixelCells over the faces (-1 outside the domain); at: between() over centres. */
export function banded(layer: Layer, nx: number, bands: number,
                       cx: Int32Array, cy: Int32Array, ax: ReturnType<typeof between>, ay: ReturnType<typeof between>,
                       out: Uint32Array = new Uint32Array(cx.length * cy.length)) {
  const W = cx.length, H = cy.length, v = layer.values;
  out.fill(0);
  const lut = lookup(layer.palette ?? []), lo = layer.lo ?? 0, k = bands / ((layer.hi ?? 1) - lo || 1);
  const ny = v.length / nx;
  for (let y = 0; y < H; y++) {
    if (cy[y] < 0) continue;
    const j = ay.index[y], fy = ay.frac[y], j1 = Math.min(j + 1, ny - 1);
    for (let x = 0; x < W; x++) {
      if (cx[x] < 0) continue;
      const i = ax.index[x], fx = ax.frac[x], i1 = Math.min(i + 1, nx - 1);
      const a = v[j * nx + i], b = v[j * nx + i1], c = v[j1 * nx + i], d = v[j1 * nx + i1];
      let value = (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy;
      if (value !== value) value = v[cy[y] * nx + cx[x]];
      if (value !== value) continue;
      const band = Math.min(bands - 1, Math.max(0, Math.floor((value - lo) * k)));
      out[y * W + x] = lut[Math.min(255, Math.floor((band + 0.5) * 256 / bands))];
    }
  }
  return out;
}

export function aligned(base: MapData, overlay: MapData) {
  return (["xc","yc","xf","yf"] as const).every(key =>
    base[key].length === overlay[key].length && base[key].every((v,i)=>v===overlay[key][i]));
}

export function composite(base: Uint32Array, top: Uint32Array, opacity: number) {
  const bottom = new Uint8ClampedArray(base.buffer);
  const source = new Uint8ClampedArray(top.buffer);
  for (let i=0; i<bottom.length; i+=4) {
    const alpha = opacity * source[i+3]/255;
    if (!alpha) continue;
    for (let j=i; j<i+3; j++)
      bottom[j] = source[j]*alpha + (bottom[i+3] ? bottom[j] : (BACKGROUND >>> ((j-i)*8)) & 255)*(1-alpha);
    bottom[i+3] = 255;
  }
}

// Choose a round kilometre interval with roughly 100 CSS pixels between lines.
export function gridStep(kmPerPixel:number) {
  const target=100*kmPerPixel, unit=10**Math.floor(Math.log10(target));
  return unit*(target/unit<1.5?1:target/unit<3.5?2:target/unit<7.5?5:10);
}

export function contourPath(lines: Float32Array, v: View, sx: number, sy: number) {
  const path = new Path2D(), n = lines.length / 2;
  for (let i = 0; i < n; i++) {
    if (Number.isNaN(lines[i])) continue;
    path.moveTo((lines[i]-v.x0)*sx, (v.y1-lines[n+i])*sy);
    while (i+1 < n && !Number.isNaN(lines[i+1])) {
      i = chord(lines,i,sx,sy);
      path.lineTo((lines[i]-v.x0)*sx, (v.y1-lines[n+i])*sy);
    }
  }
  return path;
}

/** data with its fills (base, then visible overlays) on these fixed ranges, or undefined when only
 * the server can make the colours: back to Auto, a log scale, or a diverging palette cut unevenly about 0.
 * Layers are copied, never changed: the frame cache shares them. */
export function recolour(data: MapData, was: (Bounds | undefined)[], now: (Bounds | undefined)[]): MapData | undefined {
  const uneven = (lo: number, hi: number) => lo < 0 && hi > 0 && lo !== -hi;
  let i = 0, possible = true;
  const layers = data.layers.map(l => {
    if (l.kind !== "fill") return l;
    const old = was[i], next = now[i++];
    if (old?.[0] === next?.[0] && old?.[1] === next?.[1]) return l;
    if (!next || l.log !== undefined || l.lo === null || l.hi === null || (l.zero !== false && (uneven(l.lo, l.hi) || uneven(...next)))) {
      possible = false;
      return l;
    }
    return { ...l, lo: next[0], hi: next[1] };
  });
  return possible ? { ...data, layers } : undefined;
}

export class MapCanvas {
  labels:MapLabel[]=[];
  grid?: [number,number,number,number];
  private ctx: CanvasRenderingContext2D;
  private cols: Uint32Array | null = null; // the fill's cell colours (ny, nx)
  private img: ImageData | null = null;
  private raster?: View & {bands: number};
  private even = false; // (equal cells: a pan or zoom scales one image of them)
  private cells: HTMLCanvasElement | null = null; // that image, made at the first draw
  data: MapData | null = null;
  view: View = { x0: 0, x1: 1, y0: 0, y1: 1 };

  constructor(readonly canvas: HTMLCanvasElement) {
    this.ctx = canvas.getContext("2d")!;
  }

  fill(): Layer | undefined { return this.data?.layers.find((l) => l.kind === "fill"); }
  contour(): Layer | undefined { return this.data?.layers.find((l) => l.kind === "contour"); }

  parcels?: Paths;
  geo?: { data: GeoContext; style: GeoStyle }; // (offline boundaries, in this map's own view)
  private winds: Wind[] = [];
  /** The scale, colour and density of the vectors shown, drawn at the next draw. */
  setWindLook(winds:Wind[]) {
    this.winds=this.winds.map((w,i)=>({...w,ref:winds[i]?.ref,color:winds[i]?.color,density:winds[i]?.density}));
  }
  setData(d: MapData, overlays: {layer: Layer; opacity: number}[] = [], winds: Wind[] = []) {
    if(this.data?.t!==d.t || d.panel_folder) this.parcels=undefined;
    this.winds = winds;
    this.data = overlays.length ? {...d, layers:d.layers.slice()} : d;
    this.even = Math.max(d.xc.length, d.yc.length) <= 8192 && even(d.xf) && even(d.yf); // (browsers limit canvas sizes)
    for(const {layer,opacity} of overlays)this.data.layers.push({...layer,opacity});
    this.colourFills();
  }

  /** The same frame with other colours (recolour): winds and contours stay. */
  setColours(d: MapData) { this.data = d; this.colourFills(); }

  /** No data (a linked panel in a time gap). */
  clear() { this.parcels=undefined; this.data = null; this.fills = []; this.cols = null; this.cells = null; }

  bands = 0; // (0: native cells; else filled contours in this many bands)
  windKeys: (number | undefined)[] = []; // (each vector layer's magnitude drawn KEY_PX long, from the last draw)
  contourStyles: (ContourStyle | undefined)[] = []; // (one per contour layer, in order; absent: the default)
  private fills: Layer[] = [];
  colourFills(solo?:Layer) {
    this.cols = null;
    this.raster = undefined;
    this.cells = null;
    this.fills = (solo ? [solo] : this.data?.layers.filter(l => l.kind === "fill") ?? []).map(linear);
  }

  private nativeColours() {
    if (this.cols) return this.cols;
    const [f,...above] = this.fills;
    const cols = colours(f.values, f.palette ?? [], f.lo ?? 0, f.hi ?? 1);
    for (const layer of above)
      composite(cols, colours(layer.values,layer.palette!,layer.lo!,layer.hi!),layer.opacity??1);
    return this.cols = cols;
  }

  /** Match the canvas to its on-screen size (device pixels). */
  private resize() {
    const c = this.canvas, dpr = window.devicePixelRatio || 1;
    const w = Math.round(c.clientWidth * dpr), h = Math.round(c.clientHeight * dpr);
    if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
  }

  /** Every cell's colour as an image, one pixel a cell, north up. */
  private cellImage(nx: number, ny: number, cols: Uint32Array) {
    const c = document.createElement("canvas");
    c.width = nx; c.height = ny;
    const ctx = c.getContext("2d")!, image = ctx.createImageData(nx, ny), px = new Uint32Array(image.data.buffer);
    for (let j = 0; j < ny; j++) px.set(cols.subarray(j * nx, (j + 1) * nx), (ny - 1 - j) * nx);
    ctx.putImageData(image, 0, 0);
    return c;
  }

  private drawGPU(d: MapData) {
    if (raster === undefined) raster = createRaster();
    return raster?.(this.fills[0], d.xc.length, d.yc.length, lookup);
  }

  draw() {
    this.resize();
    const d = this.data, v = this.view, W = this.canvas.width, H = this.canvas.height;
    if (!W || !H) { this.backdrop = undefined; return; }
    if (!d || !this.fills.length || (this.even && !this.bands)) {
      this.ctx.fillStyle = "#101c2b"; // (BACKGROUND)
      this.ctx.fillRect(0, 0, W, H);
      const r = d && this.fills.length && cellRect(d.xf, d.yf, v, W, H);
      if (r) {
        const image = gpuMode !== "0" && this.fills.length === 1 ? this.drawGPU(d) : undefined;
        const source = image ?? (this.cells ??= this.cellImage(d.xc.length, d.yc.length, this.nativeColours()));
        this.ctx.imageSmoothingEnabled = false;
        this.ctx.drawImage(source, r.sx, r.sy, r.sw, r.sh, r.x, r.y, r.w, r.h);
      }
    } else this.drawPixels(d, W, H);
    if(d && this.grid) this.drawGrid(this.grid);
    if(d && this.geo) drawGeography(this.ctx, this.canvas.width, this.canvas.height, v, this.geo.data, this.geo.style);
    this.drawContours();
    this.windKeys = this.winds.map((w,i)=>{
      const uv = i ? d?.winds?.[i-1] : d; // (none: storm motion unknown at this output)
      return d && uv?.u ? drawWind(this.ctx,{...d,u:uv.u,v:uv.v},v,w) : undefined;
    });
    // Keep the new background while parcel geometry catches up to the displayed output.
    if (this.parcels || this.labels.length || (this.backdrop && d && !d.panel_folder)) {
      const base = this.backdrop ??= document.createElement("canvas");
      if (base.width !== W || base.height !== H) { base.width = W; base.height = H; }
      const ctx = base.getContext("2d")!;
      ctx.globalCompositeOperation = "copy";
      ctx.drawImage(this.canvas, 0, 0);
      this.paintOverlays();
    } else this.backdrop = undefined;
  }

  // Keep exports and screenshots on the same canvas as the visible map.
  private backdrop?: HTMLCanvasElement;
  drawOverlays() {
    if (!this.backdrop) return this.draw();
    this.ctx.save();
    this.ctx.globalCompositeOperation = "copy";
    this.ctx.drawImage(this.backdrop, 0, 0);
    this.ctx.restore();
    if (this.parcels || this.labels.length) this.paintOverlays();
    else this.backdrop = undefined;
  }

  private paintOverlays() {
    const d = this.data, v = this.view, W = this.canvas.width, H = this.canvas.height;
    if(this.parcels) this.drawParcels(this.parcels);
    if(d && this.labels.length) {
      const ctx=this.ctx,w=this.canvas.clientWidth,h=this.canvas.clientHeight;
      ctx.save();
      ctx.scale(W/w,H/h);
      ctx.font="bold 13px system-ui";
      ctx.lineJoin="round";ctx.lineWidth=3;ctx.strokeStyle="#101c2b";ctx.fillStyle="#fff";
      for(const label of this.labels) {
        const point=labelPoint(label,v,d.labelTime??d.t);
        if(!point) continue;
        const x=w*point.x,y=h*point.y;
        ctx.beginPath();ctx.arc(x,y,3,0,2*Math.PI);ctx.stroke();ctx.fill();
        const left=Math.max(2,Math.min(x+7,w-ctx.measureText(label.text).width-3));
        const top=y<20?y+17:y-7;
        ctx.strokeText(label.text,left,top,w-4);ctx.fillText(label.text,left,top,w-4);
      }
      ctx.restore();
    }
  }

  /** Stretched cells and filled contours: each screen pixel finds its own cell. */
  private drawPixels(d: MapData, W: number, H: number) {
    const v = this.view, r = this.raster;
    if (this.img?.width !== W || this.img.height !== H) {
      this.img = this.ctx.createImageData(W, H);
    } else if (r && r.bands === this.bands && r.x0 === v.x0 && r.x1 === v.x1 &&
               r.y0 === v.y0 && r.y1 === v.y1) {
      // Overlays paint on the canvas and leave the fill pixels untouched.
      this.ctx.putImageData(this.img, 0, 0);
      return;
    }
    this.raster = undefined;
    const img = this.img, px = new Uint32Array(img.data.buffer);
    if (this.bands > 0) {
      const nx = d.xc.length, dx = (v.x1 - v.x0) / W, dy = -(v.y1 - v.y0) / H;
      const ci = pixelCells(d.xf, v.x0, dx, W), rj = pixelCells(d.yf, v.y1, dy, H);
      const ax = between(d.xc, v.x0, dx, W), ay = between(d.yc, v.y1, dy, H);
      banded(this.fills[0], nx, this.bands, ci, rj, ax, ay, px);
      if (this.fills.length > 1) {
        const top = new Uint32Array(px.length);
        for (const layer of this.fills.slice(1)) {
          banded(layer, nx, this.bands, ci, rj, ax, ay, top);
          composite(px, top, layer.opacity ?? 1);
        }
      }
      for (let p = 0; p < px.length; p++) if (!(px[p] >>> 24)) px[p] = BACKGROUND;
    } else {
      const cols = this.nativeColours();
      px.fill(BACKGROUND);
      const nx = d.xc.length;
      const ci = pixelCells(d.xf, v.x0, (v.x1 - v.x0) / W, W);
      const rj = pixelCells(d.yf, v.y1, -(v.y1 - v.y0) / H, H); // (rows from the top)
      for (let y = 0; y < H; y++) {
        const j = rj[y];
        if (j < 0) continue;
        const row = j * nx, o = y * W;
        for (let x = 0; x < W; x++) {
          const i = ci[x];
          if (i >= 0) { const c = cols[row + i]; if (c >>> 24) px[o + x] = c; }
        }
      }
    }
    this.raster = {...v, bands: this.bands};
    this.ctx.putImageData(img, 0, 0);
  }

  private drawGrid([xmin,xmax,ymin,ymax]:number[]) {
    const c=this.ctx,v=this.view,w=this.canvas.clientWidth,h=this.canvas.clientHeight;
    const dx=(v.x1-v.x0)/w,dy=(v.y1-v.y0)/h;
    const step=gridStep(Math.max(dx,dy));
    if(!(step>0 && Number.isFinite(step)))return;
    const left=Math.max(xmin,v.x0),right=Math.min(xmax,v.x1);
    const bottom=Math.max(ymin,v.y0),top=Math.min(ymax,v.y1);
    if(left>=right || bottom>=top || Math.max(Math.abs(left),Math.abs(right),Math.abs(top),Math.abs(bottom))/step>=Number.MAX_SAFE_INTEGER)return;
    const x=(k:number)=>(k-v.x0)/dx,y=(k:number)=>(v.y1-k)/dy;
    c.save();
    c.scale(this.canvas.width/w,this.canvas.height/h);
    c.strokeStyle="rgba(140,172,195,.19)";c.lineWidth=1; // (else the last contour label's outline width)
    c.fillStyle="#99afc6";c.font="11px system-ui";
    c.beginPath();
    for(let i=Math.ceil(left/step);i<=Math.floor(right/step);i++){
      const a=x(i*step);
      c.moveTo(a,y(top));c.lineTo(a,y(bottom));
      c.fillText(String(+(i*step).toPrecision(10)),a+3,y(bottom)-5);
    }
    for(let i=Math.ceil(bottom/step);i<=Math.floor(top/step);i++){
      const b=y(i*step);
      c.moveTo(x(left),b);c.lineTo(x(right),b);
      c.fillText(String(+(i*step).toPrecision(10)),x(left)+4,b-4);
    }
    c.stroke();c.restore();
  }

  private parcelTrails = new WeakMap<Float32Array, {
    trails: Uint8Array; bands: Path2D[]; x0:number; y1:number;
    sx:number; sy:number; dpr:number; w:number; h:number;
  }>();

  private drawParcels(paths:Paths) {
    const {lines,heads,trails,dots}=paths;
    if (useVectors("parcels",trails.length+dots.length) &&
        vectorRenderer()?.(this.ctx,this.view,parcelInstances(paths),1)) return;
    const c=this.ctx,v=this.view,dpr=window.devicePixelRatio||1;
    const w=this.canvas.width,h=this.canvas.height,sx=w/(v.x1-v.x0),sy=h/(v.y1-v.y0);
    const x=(a:number)=>(a-v.x0)*sx, y=(a:number)=>(v.y1-a)*sy;
    c.save();
    const old=this.parcelTrails.get(lines);
    let bands=old?.bands;
    if(!bands || !old || old.trails!==trails || old.x0!==v.x0 || old.y1!==v.y1 ||
       old.sx!==sx || old.sy!==sy || old.dpr!==dpr || old.w!==w || old.h!==h) {
      bands=heights.map(()=>new Path2D());
      for(let i=0;i<lines.length;i+=6) {
        const x0=x(lines[i]), y0=y(lines[i+1]), x1=x(lines[i+3]), y1=y(lines[i+4]);
        if(Math.max(x0,x1)<-dpr || Math.min(x0,x1)>w+dpr ||
           Math.max(y0,y1)<-dpr || Math.min(y0,y1)>h+dpr) continue;
        const path=bands[trails[i/6]];
        path.moveTo(x0,y0);
        path.lineTo(x1,y1);
      }
      this.parcelTrails.set(lines,{trails,bands,x0:v.x0,y1:v.y1,sx,sy,dpr,w,h});
    }
    c.lineWidth=dpr;
    bands.forEach((path,i)=>{c.strokeStyle=heights[i];c.stroke(path);});
    c.strokeStyle="#161428";
    for(let i=0;i<heads.length;i+=3) {
      const a=x(heads[i]),b=y(heads[i+1]),pad=4*dpr;
      if(a < -pad || b < -pad || a > w+pad || b > h+pad) continue;
      c.beginPath();
      c.fillStyle=heights[dots[i/3]];
      c.arc(a,b,3*dpr,0,Math.PI*2);
      c.fill(); c.stroke();
    }
    c.restore();
  }

  private paths = new WeakMap<Float32Array, {x0:number; y1:number; sx:number; sy:number; path:Path2D}>();

  private drawContours() {
    this.data?.layers.filter(l => l.kind === "contour").forEach((layer, i) => this.drawContour(layer, this.contourStyles[i] ?? CONTOUR_STYLE));
  }

  private drawContour(layer: Layer, style: ContourStyle) {
    const c = this.ctx, v = this.view;
    const sx = this.canvas.width / (v.x1 - v.x0), sy = this.canvas.height / (v.y1 - v.y0);
    const dpr = window.devicePixelRatio || 1;

    const sets: [Float32Array | undefined, number[], [number,number][]][] =
      [[layer.pos, [], layer.marks?.pos ?? []], [layer.neg, style.neg_dashed ? [5 * dpr, 4 * dpr] : [], layer.marks?.neg ?? []]];
    const {color, lw, clabel} = style;
    const labels: [number, number, string][] = [];
    for (const [lines, dash, marks] of sets) {
      if (!lines || lines.length === 0) continue;
      const accelerated = !dash.length && useVectors("contour",lines.length/2) &&
        /^#[0-9a-f]{6}$/i.test(color) && vectorRenderer()?.(c,v,segments(lines,sx,sy),lw,color);
      if (!accelerated) {
        let cached = this.paths.get(lines);
        if (!cached || cached.x0 !== v.x0 || cached.y1 !== v.y1 || cached.sx !== sx || cached.sy !== sy) {
          const path = contourPath(lines,v,sx,sy);
          cached = {x0:v.x0, y1:v.y1, sx, sy, path};
          this.paths.set(lines, cached);
        }
        c.setLineDash(dash);
        c.strokeStyle="#101c2bba"; // (a dark halo keeps any colour legible)
        c.lineWidth=(lw+1.5)*dpr;
        c.stroke(cached.path);
        c.strokeStyle=color;
        c.lineWidth=lw*dpr;
        c.stroke(cached.path);
      }
      if (clabel) labels.push(...labelSpots(lines, marks, X=>(X - v.x0) * sx, Y=>(v.y1 - Y) * sy, 150 * dpr));
    }
    c.setLineDash([]);
    if (!labels.length) return;
    c.save();
    c.font = `${11 * dpr}px system-ui`; c.textAlign = "center"; c.textBaseline = "middle";
    c.lineWidth = 3 * dpr; c.strokeStyle = "#101c2b"; c.fillStyle = color;
    for (const [X, Y, text] of labels) { c.strokeText(text, X, Y); c.fillText(text, X, Y); }
    c.restore();
  }

  /** km of a point on the canvas (CSS pixels). */
  toKm(px: number, py: number): [number, number] {
    const v = this.view, w = this.canvas.clientWidth, h = this.canvas.clientHeight;
    return [v.x0 + (px / w) * (v.x1 - v.x0), v.y1 - (py / h) * (v.y1 - v.y0)];
  }

  /** Each layer's value in the displayed cell under km (x, y), and that cell. */
  probe(x: number, y: number) {
    const d = this.data;
    if (!d) return null;
    const i = cellOf(d.xf, x), j = cellOf(d.yf, y);
    if (i < 0 || j < 0) return null;
    const nx = d.xc.length, w = d.window;
    return {
      i: w.i0 + i * w.stride, j: w.j0 + j * w.stride, stride: w.stride,
      values: d.layers.map((l) => ({ layer: l, value: l.values[j * nx + i], count:l.counts?.[j * nx + i] })),
    };
  }
}

/** Where to label contour lines: the middle point of each polyline at least min pixels
 * long, with its level.  marks: [first point index, level] per level, ascending. */
export function labelSpots(lines: Float32Array, marks: [number,number][], X: (x:number)=>number,
                           Y: (y:number)=>number, min: number): [number, number, string][] {
  const n = lines.length / 2, out: [number, number, string][] = [];
  marks.forEach(([start, level], m) => {
    const end = m + 1 < marks.length ? marks[m + 1][0] - 1 : n, text = String(+level.toPrecision(4));
    let a = start;
    while (a < end) {
      let b = a, length = 0;
      while (b + 1 < end && lines[b + 1] === lines[b + 1]) {
        length += Math.hypot(X(lines[b + 1]) - X(lines[b]), Y(lines[n + b + 1]) - Y(lines[n + b]));
        b++;
      }
      if (length >= min) { const h = (a + b) >> 1; out.push([X(lines[h]), Y(lines[n + h]), text]); }
      a = b + 2; // (past the NaN between polylines)
    }
  });
  return out;
}

export function seedBox(start:[number,number], end:[number,number], extent:[number,number,number,number]) {
  const [x,y]=start, [a,b]=end, [left,right,bottom,top]=extent;
  const box:[number,number,number,number]=[Math.max(left,Math.min(x,a)),Math.min(right,Math.max(x,a)),
    Math.max(bottom,Math.min(y,b)),Math.min(top,Math.max(y,b))];
  return box[0]<box[1] && box[2]<box[3] ? box : undefined;
}
