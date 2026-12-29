import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import type { MapQuery, RunInfo } from "../shared/api";
import { PLACES } from "./Help";
import { SCENE } from "./inspectorCards";
import { sceneParts, SceneSettings } from "./SceneSettings";

const run = { source: "r", scene_layers: true, streamlines: true, wind_frames: ["ground"],
  fields: [{ name: "w", label: "Updraft", units: "m/s", ndim: 3 }] } as unknown as RunInfo;
const q = { t: 0, scene: true, fill: "w", contour: "w", surfaces: [{ field: "w", iso: 10, color: "#fff", opacity: 1 }],
  volume: { field: "w", opacity: .5 }, arrows: "ground" } as unknown as MapQuery;
const none = () => {};

it("heads every 3D card with what is on, under tabs that Help can open", () => {
  const html = renderToStaticMarkup(<SceneSettings part="winds" q={q} setQ={none} run={run} frames={["ground"]} fields={run.fields}
    inset setInset={none} view={() => null} redrawArea={none} seeding={false} drawSeedBox={none} stopDrawing={none}/>);
  const heads = [...html.matchAll(/<summary>(.*?)<\/summary>/g)].map(m => m[1].replace(/<[^>]*>/g, ""));
  expect(heads).toEqual(expect.arrayContaining(["Surface 1 · w 10 m/s", "Volume · w", "Floor fill · Off",
    "Surface arrows · ground-relative", "Streamlines · Off", "Lighting"]));
  expect(html).not.toMatch(/<details[^>]* open/);
  expect(sceneParts(q).map(p => p.note)).toEqual([1, 1, 1, undefined]);
  const tabs = sceneParts(q).map(p => p.key);
  expect(PLACES.filter(p => p.card === SCENE && !tabs.includes(p.tab!))).toEqual([]);
});
