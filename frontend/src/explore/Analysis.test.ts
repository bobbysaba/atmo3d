import {expect,it} from "vitest";
import {swathRange} from "./Analysis";

it("shows the actual last output for inclusive and unaligned ranges",()=>{
  expect(swathRange(5,14,3)).toEqual({count:4,final:14});
  expect(swathRange(5,13,3)).toEqual({count:3,final:11});
  expect(swathRange(5,5,3)).toEqual({count:1,final:5});
});

it("distinguishes an invalid range from an invalid stride",()=>{
  expect(swathRange(4,3,1).error).toMatch(/Through/);
  for(const stride of [0,-1,1.5,NaN]) expect(swathRange(0,3,stride).error).toMatch(/Stride/);
});
