import {share} from "./Split";
import {expect,it} from "vitest";
import {fraction} from "./Shell";

it("keeps floating controls inside the available travel range",()=>{
  expect(fraction(50,200)).toBe(.25);
  expect(fraction(-1,200)).toBe(0);
  expect(fraction(300,200)).toBe(1);
  expect(fraction(0,0)).toBe(0);
});


it("keeps both sides of a split reachable during a drag",()=>{
  expect([ -1, 57, 105 ].map(share)).toEqual([20,57,80]);
});
