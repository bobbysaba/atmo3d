import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { Timeline } from "./Timeline";

const labels = ["0:00", "0:05", "0:10"];
const none = () => {};
const bar = (props: Partial<Parameters<typeof Timeline>[0]>) => renderToStaticMarkup(<Timeline labels={labels} t={1}
  shown="0:05" failed={false} error={false} playing={false} end="stop" speed={0} follow={false}
  available={false} refreshing={false} play={none} step={none} seek={none} setEnd={none} setSpeed={none}
  setFollow={none} refresh={none} retry={none} skip={none} {...props} />);
const text = (html: string) => html.replace(/<[^>]+>/g, "");

it("labels the drawn time and the pending selection separately", () => {
  expect(text(bar({}))).toContain("0:052/3");
  const pending = bar({ t: 2 });
  expect(pending).toContain('value="2"');
  expect(text(pending)).toContain("0:05 → 0:10…");
  expect(text(bar({ shown: undefined }))).toContain("0:05 loading…"); // first load: no confirmed time
});

it("keeps the last frame labeled when an output fails and offers Retry and Skip", () => {
  const failed = text(bar({ t: 2, failed: true, error: true }));
  expect(failed).toContain("0:05 → 0:10 failed");
  expect(failed).toContain("Retry 0:10");
  expect(failed).not.toContain("Skip to next"); // no next output after the last one
  expect(text(bar({ t: 1, shown: "0:00", failed: true, error: true }))).toContain("Skip to next");
  const edit = text(bar({ error: true })); // a failed edit at the time on screen is not a failed step
  expect(edit).not.toContain("Retry");
  expect(bar({ error: true })).toMatch(/<button class="play" disabled/);
});

it("offers every speed with the fast default and disables Play when there is nothing to play", () => {
  const html = bar({});
  for (const s of ["Fastest", "4×", "2×", "1×", "0.5×"]) expect(html).toContain(s);
  expect(html).toContain('aria-label="Playback speed"');
  expect(bar({ labels: ["only"], t: 0, shown: "only", end: "loop" })).toMatch(/<button class="play" disabled/);
  expect(bar({ t: 2, shown: "0:10" })).toMatch(/<button class="play" disabled/);
  expect(bar({ t: 2, shown: "0:10", end: "loop" })).not.toMatch(/<button class="play" disabled/);
});
