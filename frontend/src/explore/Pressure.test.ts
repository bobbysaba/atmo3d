import {expect,it} from "vitest";
import {pressureProgress} from "./Pressure";

it("keeps a single solve indeterminate and reports reuse on completion",()=>{
  expect(pressureProgress({done:0,total:1,reused:0}).done).toBeUndefined();
  expect(pressureProgress({done:1,total:1,reused:1}).label).toBe("Reused");
});

it("reports only completed outputs in batch progress",()=>{
  expect(pressureProgress({done:1,total:2,reused:1})).toEqual({
    done:1,total:2,label:"1/2 complete · 1 reused",
  });
});

it("does not describe a failed first output as still solving",()=>{
  expect(pressureProgress({done:0,total:1,reused:0,failed:0}).label).toBe("");
});
