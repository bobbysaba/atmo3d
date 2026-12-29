import { expect, it } from "vitest";
import { pickStreamline, sameSeed } from "./scene";

it("picks the nearest projected segment, never a gap between lines", () => {
  const frame = {
    stream_edges:[2,1], seeds:new Float32Array([30,0,1, 0,30,1]),
    flow:new Float32Array([0,0,1, 30,0,1, 30,0,1, 60,0,1, 0,30,1, 60,30,1])
  };
  const project = (x:number,y:number):[number,number] => [x*2,y*2];
  expect(pickStreamline(frame,project,90,1)?.index).toBe(0);
  expect(pickStreamline(frame,project,50,57)).toEqual({index:1,seed:[0,30,1]});
  expect(pickStreamline(frame,project,60,30)).toBeNull();
  expect(pickStreamline(frame,()=>null,90,1)).toBeNull();
  expect(sameSeed([1,2,3],[1.0005,2,3])).toBe(true);
  expect(sameSeed([1,2,3],[1,2,3.01])).toBe(false);
});
