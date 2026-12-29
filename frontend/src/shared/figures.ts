// Changing the figure the service holds (api/studio.py), apart from the Studio page so that Explore
// can send it a map without loading it.
import type { Figure, Panel } from "../studio/studio";

export async function send<T = Figure>(url: string, body?: unknown): Promise<T> {
  const response = await fetch("api/studio/" + url, { method: "POST", headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body) });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(typeof result.detail === "string" ? result.detail : "The figure could not be changed."),
    { stale: response.status === 409 });
  return result;
}
/** Explore's 3D view, which a figure's first 3D panel starts as. */
export type SceneNow = { source: string; view: unknown };
/** Opens a figure's JSON, a saved one's file, a new one of a layout or (none) an example, at output t. */
export type Opening = { doc?: unknown; path?: string; t?: number;
  layout?: { panels: { kind: string; cell: Panel["cell"] }[]; heights?: number[] }; scene?: SceneNow };
export const openFigure = (what: Opening) => send("open", what);
