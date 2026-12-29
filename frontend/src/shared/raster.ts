import type { Layer } from "./api";

export const gpuMode = new URLSearchParams(globalThis.location?.search).get("gpu");

export function mapContext(canvas:HTMLCanvasElement, raster=false) {
  if (gpuMode === "0" || typeof WebGL2RenderingContext === "undefined") return null;
  const gl = canvas.getContext("webgl2", {antialias:false, depth:false, preserveDrawingBuffer:raster,
    premultipliedAlpha:!raster, failIfMajorPerformanceCaveat:gpuMode !== "1"});
  if (!gl || gpuMode === "1") return gl;
  const info = gl.getExtension("WEBGL_debug_renderer_info");
  const name = gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER);
  return /swiftshader|llvmpipe|softpipe|software|lavapipe/i.test(name) ? null : gl;
}

export function useProgram(gl:WebGL2RenderingContext, vertex:string, fragment:string) {
  const program = gl.createProgram()!;
  function attach(type:number, source:string) {
    const shader = gl.createShader(type)!;
    gl.shaderSource(shader, "#version 300 es\n" + source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  attach(gl.VERTEX_SHADER, vertex);
  attach(gl.FRAGMENT_SHADER, fragment);
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);
  return program;
}

// One scratch canvas shared by all panels. Keep the last colored frame for pan and zoom.
export function createRaster() {
  const canvas = document.createElement("canvas");
  const gl = mapContext(canvas, true);
  if (!gl) return null;
  const program = useProgram(gl, `
    void main() {
      vec2 p = vec2(gl_VertexID == 1 ? 3. : -1., gl_VertexID == 2 ? 3. : -1.);
      gl_Position = vec4(p, 0., 1.);
    }`,
    `
    precision highp float;
    uniform highp sampler2D field;
    uniform highp sampler2D palette;
    uniform vec2 limits;
    out vec4 color;
    void main() {
      ivec2 p = ivec2(gl_FragCoord.xy);
      color = vec4(0.);
      float v = texelFetch(field, p, 0).r;
      if (isnan(v)) return;
      int i = int(clamp((v - limits.x) * limits.y, 0., 255.));
      color = texelFetch(palette, ivec2(i,0), 0);
    }`);
  if (!program) return null;
  gl.disable(gl.DITHER);
  for (const [unit,name] of ["field","palette"].entries()) {
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.uniform1i(gl.getUniformLocation(program,name),unit);
  }
  const limits = gl.getUniformLocation(program,"limits");
  const max = gl.getParameter(gl.MAX_TEXTURE_SIZE);
  let last: Float32Array | undefined, lut: string[] | undefined;
  let previousLo:number, previousHi:number;
  return (layer:Layer, nx:number, ny:number, lookup:(palette:string[])=>Uint32Array) => {
    if (gl.isContextLost() || Math.max(nx,ny)>max || !layer.palette) return;
    const lo = layer.lo ?? 0, hi = layer.hi ?? 1;
    if (canvas.width !== nx || canvas.height !== ny) {
      last = undefined;
      canvas.width = nx;
      canvas.height = ny;
    }
    if (gl.drawingBufferWidth !== nx || gl.drawingBufferHeight !== ny) return;
    if (last === layer.values && lut === layer.palette && previousLo === lo && previousHi === hi)
      return canvas;
    gl.viewport(0,0,nx,ny);
    if (last !== layer.values) {
      gl.activeTexture(gl.TEXTURE0);
      gl.texImage2D(gl.TEXTURE_2D,0,gl.R32F,nx,ny,0,gl.RED,gl.FLOAT,layer.values);
      if (gl.getError()) { last = undefined; return; }
      last = layer.values;
    }
    if (lut !== layer.palette) {
      gl.activeTexture(gl.TEXTURE1);
      gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,256,1,0,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array(lookup(layer.palette).buffer));
      if (gl.getError()) { lut = undefined; return; }
      lut = layer.palette;
    }
    gl.uniform2f(limits,lo,256/((hi-lo)||1));
    gl.drawArrays(gl.TRIANGLES,0,3);
    if (gl.isContextLost() || gl.getError()) { last = undefined; return; }
    previousLo = lo;
    previousHi = hi;
    return canvas;
  };
}
