import {expect,it} from "vitest";
import {parsed,shown} from "./AppSettings";

it("edits lists one entry per line and sends other settings as text",()=>{
  expect(shown("dirs",["/a","/b"])).toBe("/a\n/b");
  expect(parsed("dirs"," /a \n\n/b\n")).toEqual(["/a","/b"]);
  expect(parsed("list","x.csv")).toEqual(["x.csv"]);
  expect(shown("bool",true)).toBe(true);
  expect(parsed("bool",false)).toBe(false);
  expect(shown("auto_float","auto")).toBe("auto");
  expect(parsed("int"," 1200 ")).toBe("1200");
  expect(shown("str",null)).toBe("");
});
