import type { MapData, Wind } from "./api";
import { cellOf, type View } from "./map";

// Interpolate components in physical space before calculating direction.
export function velocity(d: MapData, x: number, y: number) {
  const i = cellOf(d.xc,x), j = cellOf(d.yc,y);
  if (i < 0 || j < 0 || !d.u || !d.v) return;
  const a = (x-d.xc[i])/(d.xc[i+1]-d.xc[i]), b = (y-d.yc[j])/(d.yc[j+1]-d.yc[j]);
  const n = d.xc.length, k = j*n+i;
  const sample = (p: Float32Array) => (1-b)*((1-a)*p[k]+a*p[k+1]) + b*((1-a)*p[k+n]+a*p[k+n+1]);
  const u = sample(d.u), v = sample(d.v);
  if (Number.isFinite(u) && Number.isFinite(v)) return [u,v];
}

export function barbs(speed: number) {
  const fives = Math.round(speed * 3600 / 1852 / 5);
  return { flags: Math.floor(fives/10), full: Math.floor(fives%10/2), half: fives%2 };
}

export const KEY_PX = 30; // (the wind key's arrow length)

/** A round speed (1, 2 or 5 × 10ⁿ m/s) near the 90th percentile of the calm-free speeds: the wind key. */
export function keySpeed(speeds: number[], calm = .1) {
  const s = speeds.filter(v => v >= calm).sort((a, b) => a - b);
  if (!s.length) return 20;
  const p90 = s[Math.min(s.length - 1, Math.floor(.9 * s.length))], unit = 10 ** Math.floor(Math.log10(p90)), r = p90 / unit;
  return unit * (r < 1.5 ? 1 : r < 3.5 ? 2 : r < 7.5 ? 5 : 10);
}

export const WIND_COLOR = "#eef6ff";

/** Draws the winds or another vector; returns the key speed, drawn KEY_PX long as an arrow. */
export function drawWind(c: CanvasRenderingContext2D, d: MapData, view: View, {style,ref,vector,color=WIND_COLOR,density=1}: Wind) {
  const calm = vector ? 1e-12 : .1; // (other vectors have their own units: only zero is calm)
  const ratio = window.devicePixelRatio || 1;
  const w = c.canvas.width/ratio, h = c.canvas.height/ratio;
  const dx = (view.x1-view.x0)/w, dy = (view.y1-view.y0)/h;
  const at = (x:number,y:number) => velocity(d,view.x0+x*dx,view.y1-y*dy);
  c.save();
  c.scale(ratio,ratio);
  c.fillStyle = color;
  const spacing = (style === "streamlines" ? 58 : 42) / density, shown: [number,number,number,number][] = [];
  for (let y=spacing/2; y<h; y+=spacing) for (let x=spacing/2; x<w; x+=spacing) {
    const wind = at(x,y);
    if (wind) shown.push([x,y,...wind] as [number,number,number,number]);
  }
  const key = ref ?? keySpeed(shown.map(([,,u,v]) => Math.hypot(u,v)), calm);
  for (const [x,y,u,v] of shown) {
    const speed = Math.hypot(u,v);
    const angle = Math.atan2(-v/dy,u/dx);
    c.beginPath();
    if (style === "streamlines") {
      if (speed < calm) continue;
      for (const sign of [-1,1]) {
        let a=x,b=y;
        c.moveTo(a,b);
        for (let i=0; i<20; i++) {
          const flow = at(a,b);
          if (!flow || Math.hypot(...flow)<calm) break;
          const theta = Math.atan2(-flow[1]/dy,flow[0]/dx);
          a+=sign*3*Math.cos(theta); b+=sign*3*Math.sin(theta);
          c.lineTo(a,b);
        }
      }
    }
    c.save();
    c.translate(x,y); c.rotate(angle);
    if (style === "barbs") {
      const {flags, full, half} = barbs(speed);
      if (!flags && !full && !half) c.arc(0,0,3,0,Math.PI*2);
      else {
        c.moveTo(0,0); c.lineTo(-26,0);
        let offset = -26;
        for (let n=0; n<flags && offset < 0; n++,offset+=6) {
          c.moveTo(offset,0); c.lineTo(offset,-10); c.lineTo(offset+5,0); c.closePath();
        }
        c.fill();
        for (let n=0; n<full; n++,offset+=4) {
          c.moveTo(offset,0); c.lineTo(offset-4,-10);
        }
        if (half) {
          if (!flags && !full) offset+=4;
          c.moveTo(offset,0); c.lineTo(offset-2,-5);
        }
      }
    } else if (speed >= calm) {
      const len = style === "arrows" ? speed*KEY_PX/key : 0;
      if (len) { c.moveTo(0,0); c.lineTo(len,0); }
      const head = len ? Math.min(len,5) : 5;
      c.moveTo(len-head,-head/2); c.lineTo(len,0); c.lineTo(len-head,head/2);
    }
    c.restore();
    c.lineWidth=2.6; c.strokeStyle="#101c2bb0"; c.stroke();
    c.lineWidth=1.25; c.strokeStyle=color; c.stroke();
  }
  c.restore();
  return key;
}
