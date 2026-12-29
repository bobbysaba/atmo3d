import { expect, it } from "vitest";
import { act, linePath } from "./PackageTool";

it("sends an action's further steps with the form's values until there is none", async () => {
  const sent: object[] = [], seen: (number | undefined)[] = [];
  const result = await act(async v => {
    sent.push(v);
    return sent.length < 3 ? { next: { step: sent.length }, done: sent.length, total: 3 } : { open: "/runs/x", follow: true };
  }, { site: "KTLX" }, r => seen.push(r.done));
  expect(sent).toEqual([{ site: "KTLX" }, { site: "KTLX", step: 1 }, { site: "KTLX", step: 2 }]);
  expect(seen).toEqual([1, 2, undefined]);
  expect(result.open).toBe("/runs/x");
});

it("breaks a line at missing values", () => {
  expect(linePath([1, 2, null, 4], [0, 1, 2, 3], v => v, v => v)).toBe("M1.0 0.0L2.0 1.0M4.0 3.0");
});
