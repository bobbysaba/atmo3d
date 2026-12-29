import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { Legend } from "./Legend";

it("labels the actual range and preserves transparent palette intervals", () => {
  const scale = { lo: -2, hi: 8, palette: ["#00000000", "#ff0000"] };
  const html = renderToStaticMarkup(<Legend scale={scale} units="m/s" />);
  expect(html).toContain("#00000000 0% 50%,#ff0000 50% 100%");
  expect(html).toContain("<span>-2</span><span>3</span><span>8</span>");
  expect(html).toContain("m/s");
  expect(renderToStaticMarkup(<Legend scale={{ ...scale, lo: null }} />)).toBe("");
});

it("offers only the two limits for editing", () => {
  const html = renderToStaticMarkup(<Legend scale={{ lo: 1, hi: 3, palette: ["#ffffff"] }} edit={() => {}} />);
  expect(html.match(/<button/g)).toHaveLength(2);
});

it("docks with low values at the bottom and preserves scale editing",()=>{
  const html=renderToStaticMarkup(<Legend docked scale={{lo:0,hi:5,palette:["white","red"]}} edit={()=>{}}/>);
  expect(html).toContain("legend docked");
  expect(html).toContain("linear-gradient(to top,white 0% 50%,red 50% 100%)");
  expect(html).toContain("Click to type the upper limit");
  expect(html).not.toContain("translate(");
});
