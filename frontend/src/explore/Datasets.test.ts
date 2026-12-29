import {expect,it} from "vitest";
import {catalogPaths,filterPaths,isPath,sourceLines} from "./Datasets";

it("keeps duplicate folder names distinct and promotes matching favorites without changing the catalog",()=>{
  const paths=["/one/run","/two/run","/two/test"];
  const favorites=["/two/run","/missing"];
  expect(filterPaths(paths,favorites,"RUN",false)).toEqual(["/two/run","/one/run"]);
  expect(filterPaths(paths,favorites," run  ONE ",false)).toEqual(["/one/run"]);
  expect(filterPaths(paths,favorites,"",true)).toEqual(["/two/run"]);
  expect(filterPaths(paths,favorites,"one",true)).toEqual([]);
  expect(paths[0]).toBe("/one/run");
});

it("matches catalog metadata together with paths without losing favorite filters",()=>{
  const metadata={"/a/run":"CM1 member 04","/b/run":"CM1 member 05"};
  expect(filterPaths(Object.keys(metadata),["/a/run"],"RUN cm1 04",true,metadata)).toEqual(["/a/run"]);
  expect(filterPaths(Object.keys(metadata),[],"member",false)).toEqual([]);
});

it("preserves original line numbers, whitespace and repeated matches",()=>{
  expect(sourceLines("&grid\n dx=1,\n\n ! DX\n dx=1,","dx")).toEqual([
    {number:2,line:" dx=1,"},{number:4,line:" ! DX"},{number:5,line:" dx=1,"},
  ]);
});

it("retains previous paths only while discovery is partial",()=>{
  const paths=["/open","/new"];
  const previous=["/open","/old"];
  expect(catalogPaths(previous,{paths,complete:false})).toEqual(["/open","/new","/old"]);
  expect(catalogPaths(previous,{paths,complete:true})).toEqual(paths);
});

it("tells a path from words to filter by",()=>{
  expect(["/glade/work"," /data","~/runs","~","C:\\runs"].map(isPath)).toEqual([true,true,true,true,true]);
  expect(["KTLX","cm1 04","runs/a",""].map(isPath)).toEqual([false,false,false,false]);
});
