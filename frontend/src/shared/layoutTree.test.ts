import { describe, expect, it } from "vitest";
import { fromGrid, leaves, move, remove, resetAt, resize, split, swap, validTree, type Branch } from "./layoutTree";
import { dropZone } from "../explore/ViewMove";
import { moveView, workspace } from "../explore/workspace";

describe("nested splits", () => {
  it("reads the existing grid layouts", () => {
    expect(fromGrid(["p0"], "row", 50, 50)).toEqual({ id: "p0" });
    expect(fromGrid(["p0", "t1"], "column", 50, 30)).toEqual({ dir: "column", sizes: [70, 30], children: [{ id: "p0" }, { id: "t1" }] });
    const three = fromGrid(["p0", "p1", "t2"], "row", 40, 50) as Branch;
    expect(three.dir).toBe("column");
    expect(leaves(three)).toEqual(["p0", "p1", "t2"]);
    expect((three.children[0] as Branch).sizes).toEqual([60, 40]);
    expect(leaves(fromGrid(["a", "b", "c", "d"], "row", 50, 50))).toEqual(["a", "b", "c", "d"]);
  });
  it("splits beside, flattens same-direction parents and nests across directions", () => {
    let t = split({ id: "a" }, "a", "b", "right");
    t = split(t, "b", "c", "right");
    expect(t).toEqual({ dir: "row", sizes: [50, 25, 25], children: [{ id: "a" }, { id: "b" }, { id: "c" }] });
    t = split(t, "a", "d", "bottom");
    expect(leaves(t)).toEqual(["a", "d", "b", "c"]);
    expect(((t as Branch).children[0] as Branch).dir).toBe("column");
    expect(validTree(t, ["a", "b", "c", "d"])).toBe(true);
  });
  it("closes a view, giving its share to its neighbours and collapsing single children", () => {
    const t = split(split({ id: "a" }, "a", "b"), "b", "c", "bottom");
    const r = remove(t, "c")!;
    expect(r).toEqual({ dir: "row", sizes: [50, 50], children: [{ id: "a" }, { id: "b" }] });
    expect(remove({ id: "a" }, "a")).toBeNull();
  });
  it("resizes one divider within limits and resets one branch", () => {
    const t = split({ id: "a" }, "a", "b");
    expect((resize(t, [], 0, 30) as Branch).sizes).toEqual([80, 20]);
    expect((resize(t, [], 0, 60) as Branch).sizes).toEqual([90, 10]);
    expect((resize(t, [], 0, -60) as Branch).sizes).toEqual([10, 90]);
    expect((resetAt(resize(t, [], 0, 30), []) as Branch).sizes).toEqual([50, 50]);
  });
  it("swaps by identity", () => {
    const t = split(split({ id: "a" }, "a", "b"), "b", "c");
    expect(leaves(swap(t, "a", "c"))).toEqual(["c", "b", "a"]);
  });
  it("rejects trees that do not hold exactly the views present", () => {
    const t = split({ id: "a" }, "a", "b");
    expect(validTree(t, ["a"])).toBe(false);
    expect(validTree({ dir: "row", sizes: [50, 50], children: [{ id: "a" }, { id: "a" }] }, ["a"])).toBe(false);
    expect(validTree({ dir: "row", sizes: [95, 5], children: [{ id: "a" }, { id: "b" }] }, ["a", "b"])).toBe(false);
    expect(validTree({ dir: "diagonal", sizes: [50, 50], children: [{ id: "a" }, { id: "b" }] }, ["a", "b"])).toBe(false);
  });
});

describe("moving views by drag", () => {
  it("moves a view beside another and gives its share to its old neighbours", () => {
    const grid = fromGrid(["a", "b", "c", "d"], "row", 50, 50); // 2 x 2
    const t = move(grid, "d", "a", "left");
    expect(leaves(t)).toEqual(["d", "a", "b", "c"]);
    expect(validTree(t, ["a", "b", "c", "d"])).toBe(true);
    const bottom = (t as Branch).children[1];
    expect(bottom).toEqual({ id: "c" }); // c fills the bottom row alone
  });
  it("ignores moves onto itself or onto a missing view", () => {
    const t = fromGrid(["a", "b"], "row", 50, 50);
    expect(move(t, "a", "a", "right")).toBe(t);
    expect(move(t, "a", "x", "right")).toBe(t);
  });
  it("puts the screen order in the new tree's order", () => {
    const w = workspace(3), [a, , c] = w.ids;
    const moved = moveView(w, c, a, "top");
    expect(moved.order[0]).toBe(c);
    expect(validTree(moved.tree, moved.order)).toBe(true);
  });
  it("reads an edge within a quarter of the view, else the middle", () => {
    expect(dropZone(0.1, 0.5)).toBe("left");
    expect(dropZone(0.9, 0.5)).toBe("right");
    expect(dropZone(0.5, 0.05)).toBe("top");
    expect(dropZone(0.5, 0.8)).toBe("bottom");
    expect(dropZone(0.5, 0.5)).toBe("swap");
  });
});
