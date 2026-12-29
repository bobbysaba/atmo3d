import { expect, it, vi } from "vitest";
import { HoverStore } from "./hover";
import { around, footprint, insetFrame } from "./SceneInset";

it("tells its readers about changes only, and stops after they leave",()=>{
  const store=new HoverStore(), seen=vi.fn(), leave=store.subscribe(seen);
  store.set(null);
  expect(seen).not.toHaveBeenCalled();
  const point={x:1,y:2,text:"w"};
  store.set(point); store.set(point);
  expect(seen).toHaveBeenCalledTimes(1);
  expect(store.get()).toBe(point);
  leave(); store.set(null);
  expect(seen).toHaveBeenCalledTimes(1);
});

it("frames the inset on the storm, inside the domain",()=>{
  expect(around([0,200,0,100],[80,120,0,20])).toEqual([70,130,0,25]);
  expect(around([0,200,0,100],[0,200,0,100])).toEqual([0,200,0,100]);
  const storm=new Float32Array(300).map((_,i)=>i%3===2?5:50+(i/3|0)%10);
  storm[0]=190; // (a stray cell)
  expect(footprint([undefined,storm])).toEqual([50,59,50,59]);
  expect(footprint([undefined])).toBeUndefined();
});

it("fits an area in the inset with north up",()=>{
  const {scale,X,Y}=insetFrame([0,200,0,100],100,100);
  expect(scale).toBe(.5);
  expect([X(0),X(200),Y(100),Y(0)]).toEqual([0,100,25,75]);
});
