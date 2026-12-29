import {expect,it} from "vitest";
import {renderToStaticMarkup} from "react-dom/server";
import {crossings,projection} from "./transects";
import {MapMarks} from "./MapMarks";
import {SectionSettings,sectionParts,sectionPoint} from "./Section";

it("tracks distance continuously along A–B and clamps to the endpoints",()=>{
  const line:[number,number,number,number]=[10,-4,-10,6];
  expect(sectionPoint(line,-0.1)).toEqual({x:10,y:-4});
  expect(sectionPoint(line,0.225)).toEqual({x:5.5,y:-1.75});
  expect(sectionPoint(line,1.1)).toEqual({x:-10,y:6});
  expect(sectionPoint([1,8,1,-4],0.5)).toEqual({x:1,y:2});
});

it("places the section dot in the receiving map's own window",()=>{
  const point=sectionPoint([10,20,30,40],0.25);
  const marks=(linked:boolean)=>renderToStaticMarkup(<MapMarks view={{x0:10,x1:30,y0:10,y1:30}}
    boxes={[]} samples={[]} measure={null} drawnTime={0} hover={{...point,sectionMap:0}} crosshair={linked}/>);
  expect(marks(true)).toContain('class="section-dot" style="left:25%;top:25%"');
  expect(marks(false)).not.toContain("section-dot");
});

it("keeps every settings tab mounted under one Apply, showing the open one",()=>{
  const none=()=>{};
  const style={fills:[{field:"w",opacity:0.6}],vectors:{vector:"wind",frame:"ground",across:28}};
  expect(sectionParts(style).map(p=>p.note)).toEqual([2,undefined,"on"]);
  const html=renderToStaticMarkup(<SectionSettings part="vectors" show={none} style={style} fields={[]} field="dbz"
    choose={none} frames={["ground"]} labels={["0 s"]} t={0} apply={none}/>);
  expect([...html.matchAll(/<div class="part"( hidden="")?/g)].map(m=>!m[1])).toEqual([false,false,true]);
  expect(html.match(/Apply to section/g)).toHaveLength(1);
});

it("interpolates parcel crossings only inside the finite transect and counts a shared vertex once",()=>{
  const hits:number[][]=[];
  crossings([0,0,4,0],{
    lines:Float32Array.of(1,-1,1, 3,3,5, 4,2,1, 4,0,2, 4,0,2, 4,-2,4,
      5,-1,1, 5,1,1, 0,1,2, 1,1,3),
    trails:Uint8Array.of(2,3,4,5,6),heads:new Float32Array(),dots:new Uint8Array(),agl:false,
  },(...hit)=>hits.push(hit));
  expect(hits).toEqual([[.375,2,2],[1,2,3]]);
});

it("projects a cursor onto a reversed oblique transect",()=>{
  expect(projection([4,4,0,0],2,4)).toBe(.25);
  expect(projection([4,4,0,0],-1,-1)).toBeGreaterThan(1);
});
