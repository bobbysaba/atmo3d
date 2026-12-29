import { expect, it } from "vitest";
import { maskParam, maskText, validMask } from "./masks";

const fields = [{ name: "dbz", label: "Reflectivity", units: "dBZ", group: "Cloud", ndim: 3 },
  { name: "cref", label: "Composite", units: "dBZ", group: "Cloud", ndim: 2 }];

it("validates a mask against this dataset", () => {
  expect(validMask({ field: "dbz", k: 3, op: ">=", value: 30 }, fields, 10)).toBe(true);
  expect(validMask({ field: "nope", k: 0, op: ">=", value: 30 }, fields, 10)).toBe(false);
  expect(validMask({ field: "dbz", k: 10, op: ">=", value: 30 }, fields, 10)).toBe(false);
  expect(validMask({ field: "dbz", k: 0, op: "==", value: 30 }, fields, 10)).toBe(false);
  expect(validMask({ field: "dbz", k: 0, op: "<", value: NaN }, fields, 10)).toBe(false);
});

it("sends only the mask's own keys and labels it with units and height", () => {
  expect(JSON.parse(maskParam({ field: "dbz", k: 1, op: ">", value: 30, extra: 1 } as never)))
    .toEqual({ field: "dbz", k: 1, op: ">", value: 30 });
  expect(maskParam()).toBe("");
  expect(maskText({ field: "dbz", k: 1, op: ">=", value: 30 }, fields, [0.5, 1])).toBe("where Reflectivity ≥ 30 dBZ at 1.00 km");
  expect(maskText({ field: "cref", k: 0, op: "<", value: 5 }, fields, [0.5])).toBe("where Composite < 5 dBZ");
});

it("names the sweep of a radar mask", () => {
  expect(maskText({ field: "dbz", k: 2, op: ">=", value: 30 }, fields, undefined, 5)).toBe("where Reflectivity ≥ 30 dBZ on sweep 2");
  expect(maskText({ field: "dbz", k: 0, op: ">=", value: 30 }, fields, undefined, 1)).toBe("where Reflectivity ≥ 30 dBZ");
});
