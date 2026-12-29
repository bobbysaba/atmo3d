/** An overlay's own mask (C8; api/masks.py): draw the overlay only where another field passes
 * a threshold. Sent as mask=JSON on that overlay's /api/map request. Masked cells are missing,
 * like the reader's own missing values, and the overlay's colour range ignores the mask. */
import type { Field } from "./api";
import { levelText, validLevel, type Level } from "./level";

export type FillMask = { field: string; k: Level; op: ">" | ">=" | "<" | "<="; value: number };
export const OPS: FillMask["op"][] = [">=", ">", "<=", "<"];

/** A saved mask checked against this dataset (unknown field, level out of range → dropped). */
export function validMask(m: unknown, fields: Field[], nk: number): m is FillMask {
  const x = m as FillMask;
  return !!x && typeof x === "object" && fields.some(f => f.name === x.field) && OPS.includes(x.op) &&
    Number.isFinite(x.value) && validLevel(x.k, nk);
}

export function maskParam(m?: FillMask) {
  return m ? JSON.stringify({ field: m.field, k: m.k, op: m.op, value: m.value }) : "";
}

/** "where dbz ≥ 30 dBZ at 1.0 km" for labels and legends. */
export function maskText(m: FillMask, fields: Field[], z?: number[], nk = 1) {
  const f = fields.find(f => f.name === m.field);
  const op = { ">=": "≥", ">": ">", "<=": "≤", "<": "<" }[m.op];
  const at = typeof m.k === "string" ? (f?.ndim === 2 ? "" : ` at ${levelText(m.k, z)}`) :
    f?.ndim === 3 && z?.[m.k] !== undefined ? ` at ${levelText(m.k, z)}` : !z && nk > 1 ? ` on sweep ${m.k}` : "";
  return `where ${f?.label ?? m.field} ${op} ${m.value}${f?.units ? " " + f.units : ""}${at}`;
}
