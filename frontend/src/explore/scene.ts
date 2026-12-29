import {colours,linear} from "../shared/map";
import type {Cut,Probe} from "./transects";
import { heights, parcelColors, segmentDistance2, type Paths } from "../shared/parcelData";
import type { Camera } from "./explore";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import type { MapData, RunInfo, Surface } from "../shared/api";

const TRAIL_ALPHA = 115; // of 255
const FLOW_ALPHA = .4; // (picked and pinned streamlines: 1)

export type Seed = [number, number, number];
export type Highlight = {seed: Seed; color: string};
type Flow = Pick<MapData, "flow" | "seeds"> & {stream_edges?: number[]; stream_vorticity?: boolean};
type Project = (x:number, y:number, z:number) => [number, number] | null;

export function sameSeed(a: Seed, b: Seed) {
  return a.every((v,i) => Math.abs(v-b[i]) < .001);
}

function seedAt(seeds: Float32Array, i: number): Seed {
  return [seeds[3*i], seeds[3*i+1], seeds[3*i+2]];
}

export function pickStreamline({flow, seeds, stream_edges}: Flow, project: Project, x:number, y:number) {
  if (!flow || !seeds || !stream_edges) return null;
  let best = 6 ** 2, index = -1, offset = 0;
  for (const [i, count] of stream_edges.entries()) {
    let a = project(flow[offset], flow[offset+1], flow[offset+2]);
    for (let j=0; j<count; j++, offset+=6) {
      const b = project(flow[offset+3], flow[offset+4], flow[offset+5]);
      if (a && b) {
        const distance = segmentDistance2(a,b,x,y);
        if (distance < best) { best = distance; index = i; }
      }
      a = b;
    }
  }
  return index < 0 ? null : {index, seed:seedAt(seeds,index)};
}

export function scene(canvas: HTMLCanvasElement, run: RunInfo, box?: RunInfo["extent"], moved?: () => void) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(devicePixelRatio);
  const world = new THREE.Scene();
  world.background = new THREE.Color(0x0f1b2d);
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 10000);
  camera.up.set(0, 0, 1);
  const [x0, x1, y0, y1] = box ?? run.extent;
  const width = x1 - x0, height = y1 - y0;
  const size = Math.max(width, height, 15);
  camera.position.set(0, -size * 1.4, size);
  const controls = new OrbitControls(camera, canvas);
  controls.zoomToCursor = true; // (as the wheel does on the maps)
  controls.update();
  const grid = new THREE.GridHelper(size, 10, 0x428499, 0x283c51);
  grid.rotation.x = Math.PI / 2;
  grid.scale.set(width/size,1,height/size);
  const left=-width/2, front=-height/2;
  const axes=new THREE.LineSegments(new THREE.BufferGeometry(),new THREE.LineBasicMaterial({color:0x91b4d1}));
  axes.geometry.setAttribute("position",new THREE.Float32BufferAttribute([
    left,front,0, -left,front,0, left,front,0, left,-front,0, left,front,0, left,front,15
  ],3));
  world.add(axes);
  let stretch=1, top:[number,THREE.Sprite]|undefined; // (vertical exaggeration: the world's z scale; the top's km and label)
  const labels:THREE.Sprite[]=[];
  function label(text:string,x:number,y:number,z:number) {
    const tile=document.createElement("canvas");
    tile.width=240; tile.height=48;
    const ctx=tile.getContext("2d")!;
    ctx.font="26px system-ui"; ctx.textAlign="center";
    ctx.fillStyle="#0f1b2de6"; ctx.fillRect(0,0,240,48);
    ctx.fillStyle="#dfedff"; ctx.fillText(text,120,33);
    const map=new THREE.CanvasTexture(tile);
    map.colorSpace=THREE.SRGBColorSpace;
    const sprite=new THREE.Sprite(new THREE.SpriteMaterial({map,sizeAttenuation:false}));
    sprite.position.set(x,y,z);
    sprite.scale.set(.14,.028,1);
    labels.push(sprite); world.add(sprite);
    return sprite;
  }
  label("x (km)",0,front-size*.03,0);
  label("y (km)",left-size*.05,0,0);
  label(String(+x1.toFixed(2)),-left,front,0);
  label(String(+y1.toFixed(2)),left,-front,0);
  label("("+ +x0.toFixed(2)+", "+ +y0.toFixed(2)+")",left,front,0);
  function raise(km:number) {
    if(top?.[0]===km) return;
    if(top) {world.remove(top[1]);labels.splice(labels.indexOf(top[1]),1);top[1].material.map?.dispose();top[1].material.dispose();}
    top=[km,label("z "+km+" km",left,front,km)];
    const at=axes.geometry.getAttribute("position");
    at.setZ(5,km);at.needsUpdate=true;
    axes.geometry.computeBoundingSphere();
  }
  raise(15);
  const arrows=new THREE.LineSegments(new THREE.BufferGeometry(),
    new THREE.LineBasicMaterial({color:0xffcd68}));
  const flow=new THREE.LineSegments(new THREE.BufferGeometry(),
    new THREE.LineBasicMaterial({vertexColors:true,transparent:true,depthWrite:false}));
  let frame: Flow = {}, highlights: Highlight[] = [];
  function paintFlow() {
    const {flow: vertices, seeds, stream_edges} = frame;
    if (!vertices || !seeds || !stream_edges) return;
    let colors = flow.geometry.getAttribute("color");
    if (!colors) {
      colors = new THREE.BufferAttribute(new Float32Array(vertices.length/3*4),4);
      flow.geometry.setAttribute("color",colors);
    }
    const matches = stream_edges.map((_,i) => highlights.find(h => sameSeed(h.seed,seedAt(seeds,i))));
    const base = matches.some(Boolean) ? "#526579" : "#8affbd";
    let offset = 0;
    for (const [i,count] of stream_edges.entries()) {
      const color = new THREE.Color(matches[i]?.color ?? base);
      for (let j=0; j<count*2; j++) colors.setXYZW(offset++,color.r,color.g,color.b,matches[i]?1:FLOW_ALPHA);
    }
    colors.needsUpdate = true;
  }
  // Parcel heads, streamline seeds and the linked cursor are small round dots with a dark rim.
  const dot=document.createElement("canvas");
  dot.width=dot.height=32;
  const pen=dot.getContext("2d")!;
  pen.beginPath(); pen.arc(16,16,13,0,2*Math.PI);
  pen.fillStyle="#fff"; pen.fill(); pen.lineWidth=4; pen.strokeStyle="#0f1b2d"; pen.stroke();
  const disc=new THREE.CanvasTexture(dot);
  const seeds=new THREE.Points(new THREE.BufferGeometry(),
    new THREE.PointsMaterial({color:0xdfedff,size:3*devicePixelRatio,sizeAttenuation:false,map:disc,alphaTest:.5}));
  const surfaces: THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>[] = [];
  let floor: THREE.Mesh<THREE.PlaneGeometry, THREE.MeshBasicMaterial> | undefined;
  const curtains:THREE.Mesh<THREE.PlaneGeometry,THREE.MeshBasicMaterial>[]=[];
  function clearCuts() {
    for(const mesh of curtains) {
      world.remove(mesh);
      mesh.geometry.dispose(); mesh.material.map?.dispose(); mesh.material.dispose();
    }
    curtains.length=0;
  }
  const clear = () => {
    clearCuts();
    if(floor) {
      world.remove(floor);
      floor.geometry.dispose();
      floor.material.map?.dispose();
      floor.material.dispose();
      floor=undefined;
    }
    for (const mesh of surfaces) {
      world.remove(mesh);
      mesh.geometry.dispose();
      mesh.material.dispose();
    }
    surfaces.length = 0;
  };
  const palette=[...heights,...parcelColors].map(hex=>new THREE.Color(hex));
  const trails = new THREE.LineSegments(new THREE.BufferGeometry(),
    new THREE.LineBasicMaterial({vertexColors:true,transparent:true,depthWrite:false}));
  trails.renderOrder=-1; // (before see-through surfaces, which then tint it)
  const points = new THREE.Points(new THREE.BufferGeometry(),
    new THREE.PointsMaterial({vertexColors:true,size:5*devicePixelRatio,sizeAttenuation:false,
      map:disc,alphaTest:.5}));
  const edges = box ? [
    new THREE.Plane(new THREE.Vector3(1,0,0),width/2),new THREE.Plane(new THREE.Vector3(-1,0,0),width/2),
    new THREE.Plane(new THREE.Vector3(0,1,0),height/2),new THREE.Plane(new THREE.Vector3(0,-1,0),height/2)
  ] : null;
  renderer.localClippingEnabled=!!box;
  for (const item of [trails,points,flow,seeds,arrows]) {
    item.material.clippingPlanes=edges;
    item.position.set(-x0-width/2,-y0-height/2,0);
    item.visible=false;
    world.add(item);
  }
  function replace(item:THREE.LineSegments|THREE.Points,array?:Float32Array,bands?:Uint8Array) {
    item.visible=!!array?.length;
    item.geometry.dispose();
    item.geometry=new THREE.BufferGeometry();
    if (array?.length && bands) {
      const rgba=new Uint8Array(array.length/3*4);
      const stride=item===trails?8:4;
      bands.forEach((band,i)=>{
        const {r,g,b}=palette[band];
        // Trails are faint, as in v2, except those of picked parcels.
        const alpha=item===trails && band<heights.length?TRAIL_ALPHA:255;
        for(let k=i*stride;k<(i+1)*stride;k+=4) {
          rgba[k]=Math.round(r*255);rgba[k+1]=Math.round(g*255);rgba[k+2]=Math.round(b*255);rgba[k+3]=alpha;
        }
      });
      item.geometry.setAttribute("color",new THREE.BufferAttribute(rgba,4,true));
    }
    if (array?.length) item.geometry.setAttribute("position",new THREE.BufferAttribute(array,3));
  }
  const light = new THREE.DirectionalLight(0xffffff, 3);
  light.position.set(1, -2, 3);
  const ambient = new THREE.AmbientLight(0xffffff, 1);
  world.add(grid, light, ambient);
  const marker=new THREE.Points(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3()]),
    new THREE.PointsMaterial({color:0xfbbf24,size:7*devicePixelRatio,sizeAttenuation:false,depthTest:false,transparent:true,
      opacity:.8,map:disc,alphaTest:.4}));
  marker.visible=false;
  marker.renderOrder=1000;
  world.add(marker);
  const ray=new THREE.Raycaster();
  let disposed = false;
  const draw = () => {
    if (disposed || !canvas.clientHeight) return;
    renderer.setSize(canvas.clientWidth, canvas.clientHeight, false);
    camera.aspect = canvas.clientWidth / canvas.clientHeight;
    camera.updateProjectionMatrix();
    renderer.render(world, camera);
  };
  // The light keeps its direction: the world's z scale would lift it.
  const aim=new THREE.Vector3(1,-2,3);
  const shine=()=>light.position.set(aim.x,aim.y,aim.z/stretch);
  controls.addEventListener("change", draw);
  const settled = () => moved?.(); // (the camera came to rest: one step for undo)
  controls.addEventListener("end", settled);
  const observer = new ResizeObserver(draw);
  observer.observe(canvas);
  return {
    draw,
    sections(cuts:Cut[]) {
      if(!cuts.length && !curtains.length) return;
      clearCuts();
      for(const {line:[a,b,c,d],data} of cuts) {
        const {section:s,heights:z,distance,samples}=data;
        if(!s) continue;
        const cut=linear({values:samples,lo:s.lo,hi:s.hi,log:s.log});
        const texture=new THREE.DataTexture(new Uint8Array(colours(cut.values,s.palette,cut.lo!,cut.hi!).buffer),distance.length,z.length);
        texture.colorSpace=THREE.SRGBColorSpace;
        texture.needsUpdate=true;
        const top=z[z.length-1],bottom=z[0];
        const geometry=new THREE.PlaneGeometry(Math.hypot(c-a,d-b),top-bottom);
        geometry.rotateX(Math.PI/2);
        geometry.rotateZ(Math.atan2(d-b,c-a));
        const mesh=new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({map:texture,side:THREE.DoubleSide,
          transparent:true,opacity:.78,depthWrite:false,clippingPlanes:edges}));
        mesh.position.set((a+c-x0-x1)/2,(b+d-y0-y1)/2,(top+bottom)/2);
        curtains.push(mesh);
        world.add(mesh);
      }
      draw();
    },
    cursor(p:Probe|null) {
      const visible=!!p && p.x>=x0 && p.x<=x1 && p.y>=y0 && p.y<=y1;
      if(!visible && !marker.visible) return;
      marker.visible=visible;
      if(p) marker.position.set(p.x-x0-width/2,p.y-y0-height/2,p.z??0);
      draw();
    },
    probe(u:number,v:number):Probe|undefined {
      ray.setFromCamera(new THREE.Vector2(2*u-1,1-2*v),camera);
      const inside=(hit:THREE.Intersection)=>Math.abs(hit.point.x)<=width/2 && Math.abs(hit.point.y)<=height/2;
      const hit=ray.intersectObjects(curtains,false).find(inside) ??
        ray.intersectObjects(floor?[...surfaces,floor]:surfaces,false).find(inside);
      if(hit) return {x:hit.point.x+x0+width/2,y:hit.point.y+y0+height/2,z:hit.point.z/stretch};
    },
    pickStreamline(x:number, y:number) { return pickStreamline(frame,this.project,x,y); },
    hasVorticity() { return !!frame.stream_vorticity; },
    highlight(lines: Highlight[]) {
      highlights = lines;
      paintFlow();
      draw();
    },
    /** The view's top (km, for the axis) and how many times heights are stretched. */
    vertical(km:number, times:number) {
      raise(km);
      stretch=times; world.scale.z=times; shine();
      draw();
    },
    parcels(paths?:Paths) {
      replace(trails,paths?.lines,paths?.trails);
      replace(points,paths?.heads,paths?.dots);
      draw();
    },
    reset: () => {controls.reset(); draw(); settled();},
    zoom(factor: number) {
      camera.position.sub(controls.target).multiplyScalar(factor).add(controls.target);
      controls.update(); draw(); settled();
    },
    place(saved: Camera) {
      camera.position.fromArray(saved.position);
      controls.target.fromArray(saved.target);
      controls.update(); draw();
    },
    /** CSS px in the canvas of a point in grid km (as Paths: x, y km, z km), or null when it
     * is behind the camera or outside the view (parcel picking, parcels.pickHead). */
    project(x: number, y: number, z: number): [number, number] | null {
      if(box && (x<x0 || x>x1 || y<y0 || y>y1)) return null;
      const v = new THREE.Vector3(x - x0 - width / 2, y - y0 - height / 2, z * stretch).project(camera);
      if (!(v.z > -1 && v.z < 1) || Math.abs(v.x) > 1 || Math.abs(v.y) > 1) return null;
      return [(v.x + 1) / 2 * canvas.clientWidth, (1 - v.y) / 2 * canvas.clientHeight];
    },
    /** Directional and ambient light strengths, and the directional light's azimuth
     * (degrees clockwise from north) and elevation (degrees). */
    lighting(direct: number, fill: number, azimuth: number, elevation: number) {
      const a = azimuth * Math.PI / 180, e = elevation * Math.PI / 180;
      light.intensity = direct; ambient.intensity = fill;
      aim.set(Math.sin(a) * Math.cos(e), Math.cos(a) * Math.cos(e), Math.sin(e)); shine();
      draw();
    },
    /** Look straight down, from the south, or from the east, at the domain centre. */
    look(from: "top" | "south" | "east") {
      controls.target.set(0, 0, 0);
      const [x, y, z] = { top: [0, -0.001, size * 2], south: [0, -size * 1.8, 2], east: [size * 1.8, 0, 2] }[from];
      camera.position.set(x, y, z);
      controls.update();
      draw();
      settled();
    },
    camera: () => ({ position: camera.position.toArray(), target: controls.target.toArray() }),
    style(styles: Surface[]) {
      for(const mesh of surfaces) {
        const s=styles[mesh.userData.surface];
        if(!s) continue;
        const m=mesh.material;
        m.color.set(s.color);
        m.opacity=s.opacity;
        m.transparent=s.opacity<1;
        m.depthWrite=!m.transparent;
        m.needsUpdate=true;
      }
      draw();
    },
    update(frames: MapData[], styles: Surface[], saved?: Camera) {
      if (saved) {
        camera.position.fromArray(saved.position);
        controls.target.fromArray(saved.target);
        controls.update();
      }
      clear();
      const {floorShape,floorXYZ,floorRGBA}=frames[0];
      if(floorShape && floorXYZ && floorRGBA) {
        const [rows,cols]=floorShape;
        const geometry=new THREE.PlaneGeometry(1,1,cols-1,rows-1);
        geometry.setAttribute("position",new THREE.BufferAttribute(floorXYZ,3));
        // Grid rows start in the south. PlaneGeometry starts at the top of the texture.
        const map=new THREE.DataTexture(new Uint8Array(floorRGBA),cols,rows);
        map.flipY=true;
        map.colorSpace=THREE.SRGBColorSpace;
        map.needsUpdate=true;
        floor=new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({
          map,side:THREE.DoubleSide,alphaTest:.5,clippingPlanes:edges,polygonOffset:true,polygonOffsetFactor:1,polygonOffsetUnits:1,
        }));
        floor.position.set(-x0-width/2,-y0-height/2,0);
        world.add(floor);
      }
      replace(arrows,frames[0].arrows);
      frame = frames[0];
      replace(flow,frame.flow);
      paintFlow();
      replace(seeds,frames[0].seeds);
      const shells=frames[0].shells??[];
      [...frames,...shells].forEach(({xyz, faces}, i) => {
        if (!xyz || !faces) return;
        const {color, opacity} = styles[i] ?? shells[i-frames.length];
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute("position", new THREE.BufferAttribute(xyz, 3));
        geometry.setIndex(new THREE.BufferAttribute(new Uint32Array(faces), 1));
        geometry.computeVertexNormals();
        const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({
          clippingPlanes:edges,color, opacity, transparent: opacity < 1, depthWrite: opacity === 1, side: THREE.DoubleSide,
        }));
        mesh.position.set(-x0-width/2, -y0-height/2, 0);
        if(i>=frames.length) mesh.renderOrder=i+1;
        if(i<frames.length) mesh.userData.surface=i;
        surfaces.push(mesh);
        world.add(mesh);
      });
      draw();
    },
    dispose() {
      disposed = true;
      observer.disconnect();
      controls.dispose();
      clear();
      for(const label of labels) {label.material.map?.dispose();label.material.dispose();}
      for(const item of [trails,points,flow,seeds,arrows,axes,marker]) {item.geometry.dispose();item.material.dispose();}
      disc.dispose();
      grid.dispose();
      renderer.dispose();
    },
  };
}
