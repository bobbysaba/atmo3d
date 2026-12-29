import type { View } from "./map";
import { heights, type Paths } from "./parcelData";
import { gpuMode, mapContext, useProgram } from "./raster";

// Collapse short runs only when every skipped vertex stays within 0.35 device
// pixels of the chord. Keep turns, gaps and the original points for labels.
export function chord(lines:Float32Array, i:number, sx:number, sy:number) {
  const n=lines.length/2;
  let end = i+1;
  extend: while (end+1 < n && end-i < 8 && !Number.isNaN(lines[end+1])) {
    const dx = (lines[end+1]-lines[i])*sx, dy = (lines[n+end+1]-lines[n+i])*sy;
    const length2 = dx*dx + dy*dy;
    if (!length2) break;
    let previous = 0;
    for (let j=i+1; j<=end; j++) {
      const x = (lines[j]-lines[i])*sx, y = (lines[n+j]-lines[n+i])*sy;
      const along = x*dx + y*dy, cross = x*dy - y*dx;
      if (along < previous || along > length2 || cross*cross > 0.35**2 * length2) break extend;
      previous = along;
    }
    end++;
  }
  return end;
}

// One instance per segment. NaN separators must never become connecting lines.
export function segments(lines:Float32Array,sx:number,sy:number) {
  const n = lines.length/2, data = new Float32Array(n*5);
  let j = 0;
  for (let i=0; i<n; i++) {
    if (Number.isNaN(lines[i])) continue;
    while (i+1<n && !Number.isNaN(lines[i+1])) {
      data[j++] = lines[i]; data[j++] = lines[i+n];
      i = chord(lines,i,sx,sy);
      data[j++] = lines[i]; data[j++] = lines[i+n]; data[j++] = 0;
    }
  }
  return data.subarray(0,j);
}

const swatches = heights.map(h=>parseInt(h.slice(1),16));
export function parcelInstances({lines,heads,trails,dots}:Paths) {
  const data = new Float32Array((trails.length+dots.length)*5);
  // Match Canvas2D's height-band paint order at crossings.
  const offsets = new Uint32Array(swatches.length);
  for (const band of trails) offsets[band]++;
  let j = 0;
  offsets.forEach((count,i)=>{ offsets[i]=j; j+=count*5; });
  for (let i=0; i<trails.length; i++) {
    const band=trails[i], k=offsets[band], a=i*6;
    data[k]=lines[a]; data[k+1]=lines[a+1];
    data[k+2]=lines[a+3]; data[k+3]=lines[a+4];
    data[k+4]=swatches[band]; offsets[band]+=5;
  }
  for (let i=0; i<dots.length; i++) {
    data[j++]=heads[3*i]; data[j++]=heads[3*i+1];
    data[j++]=heads[3*i]; data[j++]=heads[3*i+1];
    data[j++]=-swatches[dots[i]];
  }
  return data;
}

function createVectors() {
  const canvas=document.createElement("canvas"), gl=mapContext(canvas);
  if (!gl) return;
  const program=useProgram(gl,`
    layout(location=0) in vec4 ends;
    layout(location=1) in float rgb;
    uniform vec4 transform;
    uniform vec2 size;
    uniform float dpr, radius;
    uniform vec4 ink;
    out vec2 local;
    flat out float len, r;
    flat out vec4 paint;
    flat out int kind;
    void main(){
      vec2 a=(ends.xy-transform.xy)*transform.zw;
      vec2 delta=(ends.zw-ends.xy)*transform.zw;
      len=length(delta);
      vec2 dir=len>0. ? delta/len : vec2(1.,0.);
      kind=rgb<0. ? 2 : rgb>0. ? 1 : 0;
      r=kind==2 ? 3.5*dpr : radius;
      float pad=r+1.;
      local=vec2((gl_VertexID & 1)==0 ? -pad : len+pad, gl_VertexID<2 ? -pad : pad);
      vec2 p=a+dir*local.x+vec2(-dir.y,dir.x)*local.y;
      gl_Position=vec4(p/size*2.-1.,0.,1.);
      int c=int(abs(rgb));
      paint=kind==0 ? ink : vec4(vec3(c>>16,(c>>8)&255,c&255)/255.,1.);
    }`,`
    precision highp float;
    precision highp int;
    uniform float dpr;
    in vec2 local;
    flat in float len, r;
    flat in vec4 paint;
    flat in int kind;
    out vec4 color;
    void main(){
      float end=max(-local.x,local.x-len);
      float dist=length(vec2(max(end,0.),local.y));
      float coverage=clamp(r+.5-dist,0.,1.);
      if(kind==1) coverage=clamp(.5-end,0.,1.)*clamp(r+.5-abs(local.y),0.,1.);
      vec3 fill=paint.rgb;
      if(kind==2) fill=mix(fill,vec3(22.,20.,40.)/255.,clamp(dist-r+dpr+.5,0.,1.));
      color=vec4(fill,1.)*(coverage*paint.a);
    }`);
  if(!program) return;
  gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
  for(const i of [0,1]){
    gl.enableVertexAttribArray(i);
    gl.vertexAttribPointer(i,i ? 1 : 4,gl.FLOAT,false,20,i*16);
    gl.vertexAttribDivisor(i,1);
  }
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
  const [transform,size,dpr,radius,ink]=["transform","size","dpr","radius","ink"].map(k=>gl.getUniformLocation(program,k));
  return (ctx:CanvasRenderingContext2D,v:View,data:Float32Array,lw:number,color?:string)=>{
    const {width:w,height:h}=ctx.canvas, scale=window.devicePixelRatio||1;
    if(gl.isContextLost()) return false;
    if(canvas.width!==w) canvas.width=w;
    if(canvas.height!==h) canvas.height=h;
    if(gl.drawingBufferWidth!==w || gl.drawingBufferHeight!==h) return false;
    gl.viewport(0,0,w,h);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform4f(transform,v.x0,v.y0,w/(v.x1-v.x0),h/(v.y1-v.y0));
    gl.uniform2f(size,w,h);
    gl.uniform1f(dpr,scale);
    gl.bufferData(gl.ARRAY_BUFFER,data,gl.STREAM_DRAW);
    const stroke=(width:number,c:number,alpha:number)=>{
      gl.uniform1f(radius,width*scale/2);
      gl.uniform4f(ink,(c>>16)/255,((c>>8)&255)/255,(c&255)/255,alpha);
      gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,data.length/5);
    };
    if(color) {
      // Overlapping segments share one translucent halo at their joins.
      gl.blendEquation(gl.MAX);
      stroke(lw+1.5,0x101c2b,186/255);
      gl.blendEquation(gl.FUNC_ADD);
    }
    stroke(lw,color ? parseInt(color.slice(1),16) : 0,1);
    if(gl.getError() || gl.isContextLost()) return false;
    ctx.drawImage(canvas,0,0);
    return true;
  };
}

let render: ReturnType<typeof createVectors> | null;
export function vectorRenderer() {
  if(render===undefined) render=createVectors() ?? null;
  return render;
}

// The M4 Pro crossover was between 54k and 108k solid vertices at DPR 2.
export function useVectors(kind:"contour"|"parcels", count:number, mode=gpuMode) {
  if (mode === "0" || !count) return false;
  if (mode === "1") return true;
  return count >= (kind === "contour" ? 80_000 : 4096);
}
