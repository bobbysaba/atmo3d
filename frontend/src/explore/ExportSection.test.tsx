import {expect,it,vi} from "vitest";
import {renderToStaticMarkup} from "react-dom/server";
import {ExportSection} from "./ExportSection";

it("keeps layout capture available when a secondary map has no matching output",()=>{
  const action=vi.fn();
  const html=renderToStaticMarkup(<ExportSection solo={false} canSave save={action} load={action}
    refreshing={false} targets={["Map 1","Map 2"]} target="Map 2" choose={action} capture={action}
    png={{missing:true,disabled:false,run:action}}/>);
  expect(html).toContain('selected="">Map 2');
  expect(html).toContain('disabled="">Selected view PNG');
  expect(html).toContain('<button>Visible layout PNG</button>');
  expect(html).not.toContain("figure JSON");
});
