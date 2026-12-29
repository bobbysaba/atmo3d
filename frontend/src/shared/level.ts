/** The surface a map layer is on (api/levels.py): a model level or radar sweep's number,
 * "1.5km" above ground, "1.5msl" above sea level, or the column's "max" or "min". */
export type Level = number | string;
type Levels = { nk: number; z?: number[] };

const height = (k: Level) => typeof k === "string" ? /^(\d{1,3}(?:\.\d{1,4})?)(km|msl)$/.exec(k) : null;

export function validLevel(k: unknown, nk: number): k is Level {
  return typeof k === "string" ? k === "max" || k === "min" || !!height(k) :
    Number.isInteger(k) && (k as number) >= 0 && (k as number) < Math.max(1, nk);
}

/** How a Level is set: by number, by height, or a column extreme. */
export function levelMode(k: Level): "level" | "km" | "msl" | "max" | "min" {
  return typeof k === "number" ? "level" : k === "max" || k === "min" ? k : (height(k)?.[2] as "km" | "msl" | undefined) ?? "level";
}

export const levelKm = (k: Level, z?: number[]): number | undefined =>
  typeof k === "number" ? z?.[k] : height(k) ? Number(height(k)![1]) : undefined;

export function levelText(k: Level, z?: number[]) {
  const mode = levelMode(k);
  return mode === "max" || mode === "min" ? "column " + mode : mode === "km" ? levelKm(k) + (z ? " km AGL" : " km") : mode === "msl" ? levelKm(k) + " km MSL" :
    z ? `${z[k as number]?.toFixed(2) ?? "—"} km` : `sweep ${k}`;
}

/** Keep a numbered level within nk levels; the other kinds hold on any run. */
export const clampLevel = (k: Level, nk: number): Level => typeof k === "number" ? Math.min(Math.max(k, 0), nk - 1) : k;

const STEP = 0.25; // (km an arrow key moves a height)
/** The level dk steps up: the next model level, or the next quarter kilometre. A column extreme stays. */
export function stepLevel(k: Level, dk: number, { nk, z }: Levels): Level {
  const mode = levelMode(k);
  if (typeof k === "number") return clampLevel(k + dk, nk);
  if (mode === "max" || mode === "min") return k;
  const km = levelKm(k)!, next = dk > 0 ? Math.floor(km / STEP + 1e-6) + 1 : Math.ceil(km / STEP - 1e-6) - 1;
  return Math.min(Math.max(next * STEP, 0), z?.length ? Math.max(z[z.length - 1], km) : 20) + mode;
}
