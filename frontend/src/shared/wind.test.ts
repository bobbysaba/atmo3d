import { expect, it, vi } from "vitest";
import type {MapData} from "./api";
import { drawWind, keySpeed, KEY_PX } from "./wind";

it("keys the arrows to a round speed near the 90th percentile of the shown winds", () => {
  expect(keySpeed(Array.from({ length: 100 }, (_, i) => i + 1))).toBe(100); // (p90 91 m/s)
  expect(keySpeed([3, 12, 12, 12, 12, 12, 12, 12, 12, 12])).toBe(10);
  expect(keySpeed([0.5, 1.8, 2.4, 2.6, 2.4])).toBe(2);
  expect(keySpeed([40, 40, 40])).toBe(50);
  expect(keySpeed([0, 0.05])).toBe(20); // (calm: the old fixed key)
  expect(keySpeed([])).toBe(20);
});

it("draws a 10 m/s wind at half the key length for a 20 m/s reference",()=>{
  const axis=new Float32Array([0,1]);
  const data={xc:axis,yc:axis,u:new Float32Array(4).fill(10),v:new Float32Array(4)} as MapData;
  const lineTo=vi.fn();
  const ctx={canvas:{width:42,height:42},lineTo,save(){},restore(){},scale(){},translate(){},
    rotate(){},beginPath(){},moveTo(){},stroke(){}} as unknown as CanvasRenderingContext2D;
  vi.stubGlobal("window",{devicePixelRatio:1});
  try {
    const view={x0:0,x1:1,y0:0,y1:1};
    const wind={style:"arrows" as const,frame:"ground",k:0};
    expect(drawWind(ctx,data,view,{...wind,ref:20})).toBe(20);
    expect(lineTo).toHaveBeenNthCalledWith(1,KEY_PX/2,0);
    lineTo.mockClear();
    expect(drawWind(ctx,data,view,wind)).toBe(10);
    expect(lineTo).toHaveBeenNthCalledWith(1,KEY_PX,0);
  } finally {vi.unstubAllGlobals();}
});

it("scales small vectors by their own units and thins or fills the grid by density",()=>{
  const axis=new Float32Array([0,1]);
  const data={xc:axis,yc:axis,u:new Float32Array(4).fill(.02),v:new Float32Array(4)} as MapData;
  const translate=vi.fn();
  const ctx={canvas:{width:84,height:84},translate,lineTo(){},save(){},restore(){},scale(){},
    rotate(){},beginPath(){},moveTo(){},stroke(){}} as unknown as CanvasRenderingContext2D;
  vi.stubGlobal("window",{devicePixelRatio:1});
  try {
    const view={x0:0,x1:1,y0:0,y1:1};
    const arrows={style:"arrows" as const,frame:"ground",k:0};
    expect(drawWind(ctx,data,view,arrows)).toBe(20); // (a 0.02 m/s wind is calm)
    expect(drawWind(ctx,data,view,{...arrows,vector:"hvort"})).toBeCloseTo(.02);
    expect(translate).toHaveBeenCalledTimes(8);
    translate.mockClear();
    drawWind(ctx,data,view,{...arrows,density:2});
    expect(translate).toHaveBeenCalledTimes(16);
  } finally {vi.unstubAllGlobals();}
});
