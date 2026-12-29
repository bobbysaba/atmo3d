import {expect,it} from "vitest";
import {movePlot,plotAt,zoomBox,parcelImage,motionPosition} from "./soundingZoom";

const axes={
    skew:{frame:[0,0,.5,1],transform:[[100,20,-30],[0,1,2]]},
    hodo:{frame:[.6,0,1,1],transform:[[100,0,-80],[0,-100,50]]},
};

it("clips reverse drags to the starting plot and reads bottom-edge temperatures",()=>{
  expect(zoomBox(axes,[.4,1],[.1,0])).toEqual({skew:[0,30,1000,100]});
  expect(zoomBox(axes,[.9,.25],[.1,.75])).toEqual({hodo:[-20,10,-25,25]});
  expect(zoomBox(axes,[.55,.5],[.9,.8])).toBeUndefined();
});

it("hides the two inactive parcel layers and positions motion in the zoomed hodograph",()=>{
  const image="data:image/svg+xml;base64,"+btoa("<svg></svg>");
  const svg=atob(parcelImage(image,"mu").split(",")[1]);
  expect(svg).toContain("parcel-ml-");
  expect(svg).toContain("parcel-sb-");
  expect(svg).not.toContain("parcel-mu-");
  const transform=[[100,0,-80],[0,-100,50]];
  expect(motionPosition(transform,[0,0])![0]).toBeCloseTo(518.4);
  expect(motionPosition(transform,[0,0])![1]).toBeCloseTo(181.44);
  expect(motionPosition(transform,null)).toBeNull();
});

it("pans the selected plot against the drag and preserves its scale",()=>{
  expect(plotAt(axes,[.55,.5])).toBeUndefined();
  expect(plotAt(axes,[.8,.5])).toBe("hodo");
  const view=movePlot(axes,"hodo",[.75,.5],[.85,.75])!;
  expect(view.skew).toBeUndefined();
  expect(view.hodo![0]).toBeCloseTo(-30);
  expect(view.hodo![1]).toBeCloseTo(10);
  expect(view.hodo!.slice(2)).toEqual([-25,75]);
  const [a,b,c,d]=movePlot(axes,"skew",[.25,.5],[.25,.75])!.skew!;
  expect([a,b]).toEqual([-15,35]);
  expect(c).toBeCloseTo(10**2.75);
  expect(c/d).toBeCloseTo(10);
});

it("zooms around the cursor and refuses unusably small windows",()=>{
  const anchor=[.7,.25];
  const bounds=movePlot(axes,"hodo",anchor,anchor,.5)!.hodo!;
  expect(bounds[0]).toBeCloseTo(-15);
  expect(bounds[1]).toBeCloseTo(5);
  expect(bounds.slice(2)).toEqual([-12.5,37.5]);
  expect(movePlot(axes,"hodo",anchor,anchor,.00001)).toBeUndefined();
  const [, ,bottom,top]=movePlot(axes,"skew",[.2,.8],[.2,.1])!.skew!;
  expect(bottom).toBeCloseTo(1200);
  expect(top).toBeCloseTo(120);
});
