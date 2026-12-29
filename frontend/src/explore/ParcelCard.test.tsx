import {renderToStaticMarkup} from "react-dom/server";
import {expect,it,vi} from "vitest";
import {ParcelCard} from "./ParcelCard";

it("shows the selected and pinned profiles, extra variable choices and inspection time",()=>{
  const data={times:[0,10,30],ids:[0,7],units:{w:"m/s",z:"km"},available:{w:"m/s",z:"km",u:"m/s"},
    arr:{w:Float32Array.of(1,2,3,4,5,6),z:Float32Array.of(0,0,1,1,2,2)}};
  const p={run:{source:"run",times:[0,30]},histories:[data],at:10} as unknown as Parameters<typeof ParcelCard>[0]["p"];
  const html=renderToStaticMarkup(<ParcelCard choice="w" choose={vi.fn()} p={p} ids={[7,0]} change={vi.fn()} stop={vi.fn()}/>);
  expect(html).toContain("Pin</button>");
  expect(html).toContain("Unpin</button>");
  expect(html).toContain("u · m/s");
  expect(html).toContain("Height (km)");
  expect(html).toContain("10 s");
  expect(html.match(/M168 6V96/g)).toHaveLength(2);
});
