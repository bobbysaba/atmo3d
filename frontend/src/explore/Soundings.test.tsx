import {expect,it} from "vitest";
import {parameterRows,sampleAt,type Sample} from "./Soundings";

it("filters diagnostics across samples and switches only levels with pressure values",()=>{
  const rows=[
    ["Thermodynamics",""],["SB LCL","500","600","m"],["ML LFC","900","950","m"],
    ["Kinematics",""],["0–6 km shear","12","16","kt"],["Effective SRH","80","90","m²/s²"],
    ["STP (fixed)","1","2",""],
  ];
  const data={rows,pressure:{"SB LCL":["950","940","hPa"]}};
  expect(parameterRows(data,true,true)).toEqual([
    ["SB LCL","950","940","hPa"],rows[2],rows[4],rows[5],
  ]);
  expect(parameterRows(data,false,false)).toEqual(rows);
});

it("keeps pins fixed and translates live storm boxes from the original fix",()=>{
  const point:Sample={x:3,y:4,t:0,box:[2,4,3,5]};
  const track={0:{x:1,y:2,source:"manual"},1:{x:4,y:1,source:"manual"}} as const;
  const extent:[number,number,number,number]=[0,10,0,10];
  expect(sampleAt(point,1,track,extent)).toEqual(point);
  expect(sampleAt({...point,mode:"live"},1,track,extent)).toEqual({...point,mode:"live",t:1});
  const moving={...point,mode:"storm"} as const;
  const result=sampleAt(moving,1,track,extent);
  expect(result).toMatchObject({x:6,y:3,t:1,box:[5,7,2,4]});
  expect(sampleAt({...result,mode:undefined},0,track,extent)).toMatchObject({x:6,y:3,t:1});
  expect(sampleAt(moving,2,track,extent).gap).toMatch(/fix/);
  expect(sampleAt(moving,1,track,[0,6,0,10]).gap).toMatch(/grid/);
  expect(point.box).toEqual([2,4,3,5]);
});
