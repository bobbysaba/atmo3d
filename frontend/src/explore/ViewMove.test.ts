import { expect, it, vi } from "vitest";
import { DragGrip, dropTarget } from "./ViewMove";

const data = { types: [] as string[], setData(type: string) { this.types.push(type); }, effectAllowed: "", dropEffect: "" };
const event = (type: string, clientX: number, clientY: number) =>
  Object.assign(new Event(type, { cancelable: true }), { clientX, clientY, dataTransfer: data });
const panel = () => Object.assign(new EventTarget(), {
  getBoundingClientRect: () => ({ left: 0, top: 0, width: 100, height: 100 }), contains: () => false }) as unknown as HTMLElement;

it("takes a drop from the panel's own element, where portaled content sends it", () => {
  const el = panel(), setAt = vi.fn(), apply = vi.fn();
  const detach = dropTarget("t1", true, undefined, setAt, apply).ref(el);
  DragGrip({ id: "p0", name: "map 1" }).props.onDragStart({ dataTransfer: data });
  const over = event("dragover", 50, 50);
  el.dispatchEvent(over);
  expect(over.defaultPrevented).toBe(true); // (else the browser refuses the drop)
  expect(setAt).toHaveBeenLastCalledWith({ id: "t1", zone: "swap" });
  el.dispatchEvent(event("drop", 5, 50));
  expect(apply.mock.calls).toEqual([["p0", "left"]]);
  detach?.();
  DragGrip({ id: "p0", name: "map 1" }).props.onDragStart({ dataTransfer: data });
  el.dispatchEvent(event("drop", 5, 50));
  expect(apply).toHaveBeenCalledTimes(1);
});

it("refuses a view dropped on itself, and any while the panels cannot move", () => {
  const apply = vi.fn();
  for (const [id, enabled] of [["p0", true], ["t1", false]] as const) {
    const el = panel();
    dropTarget(id, enabled, undefined, () => {}, apply).ref(el);
    DragGrip({ id: "p0", name: "map 1" }).props.onDragStart({ dataTransfer: data });
    const over = event("dragover", 50, 50);
    el.dispatchEvent(over);
    el.dispatchEvent(event("drop", 50, 50));
    expect(over.defaultPrevented).toBe(false);
  }
  expect(apply).not.toHaveBeenCalled();
});
