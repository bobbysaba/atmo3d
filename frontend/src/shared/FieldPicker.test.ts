import {expect,it} from "vitest";
import {createElement} from "react";
import {renderToStaticMarkup} from "react-dom/server";
import {FieldPicker,matchingFields,recentFields} from "./FieldPicker";

const fields=[
  {name:"cref",label:"Composite dbz",units:"dBZ",group:"Cloud",ndim:2,derived:true},
  {name:"dbz",label:"Reflectivity",units:"dBZ",group:"Cloud",ndim:3},
  {name:"winterp",label:"Vertical velocity",units:"m/s",group:"Wind",ndim:3},
];

it("ranks exact names ahead of matching labels and units without changing the catalog",()=>{
  const search=(q:string)=>matchingFields(fields,"All fields",q,[],[]).map(f=>f.name);
  expect(search(" DBZ ")).toEqual(["dbz","cref"]);
  expect(search("vELocity")).toEqual(["winterp"]);
  expect(search("CLOUD")).toEqual(["cref","dbz"]);
  expect(search("m/S")).toEqual(["winterp"]);
  expect(search("")).toEqual(["cref","dbz","winterp"]);
});

it("keeps twelve distinct recent names in selection order and skips unavailable fields",()=>{
  const recent=recentFields("winterp",["missing","dbz","winterp","dbz","cref",...Array.from({length:12},(_,i)=>String(i))]);
  expect(recent).toHaveLength(12);
  expect(matchingFields(fields,"Recent","",[],recent)).toEqual([fields[2],fields[1],fields[0]]);
  expect(matchingFields(fields,"Favorites","",["missing","cref"],recent)).toEqual([fields[0]]);
  expect(matchingFields(fields,"Derived","",[],recent)).toEqual([fields[0]]);
});

it("offers Off only for callers that opt in and keeps picker controls out of form submission",()=>{
  for(const title of ["Contour","Map 2","Condition 1","Analyze","Fill 2"]) {
    const html=renderToStaticMarkup(createElement(FieldPicker,{
      fields,title,off:title==="Contour",value:"dbz",choose:()=>{},
    }));
    expect(html.includes(">Off</button>")).toBe(title==="Contour");
    expect(html).toContain(title+" field: dbz");
    expect(html).not.toMatch(/<button(?! type="button")/);
  }
});

it("finds fields by the reader's aliases and ranks an exact alias first",()=>{
  const wofs=[{name:"REFL_10CM",label:"Simulated reflectivity",units:"dBZ",group:"Radar",ndim:3,aliases:["refl","reflectivity"]},
    {name:"W",label:"Vertical velocity",units:"m/s",group:"Wind",ndim:3,aliases:["w"]},
    {name:"REFL_COM",label:"Composite reflectivity",units:"dBZ",group:"Radar",ndim:2}];
  const search=(q:string)=>matchingFields(wofs,"All fields",q,[],[]).map(f=>f.name);
  expect(search("refl")).toEqual(["REFL_10CM","REFL_COM"]);
  expect(search("reflectivity")).toEqual(["REFL_10CM","REFL_COM"]);
  expect(search("w")[0]).toBe("W");
});

it("lists your own fields under Your fields",()=>{
  const mine=[...fields,{name:"grw",label:"Ground speed",units:"m/s",group:"User",ndim:3,derived:true,
    user:{expr:"hypot(u + umove, v + vmove)",label:"Ground speed",editable:true}}];
  expect(matchingFields(mine,"Your fields","",[],[]).map(f=>f.name)).toEqual(["grw"]);
});
