import type { Layer, Panel } from "../shared/api";

/** Which views change together. App reads the groups from each map's own state, with map 1
 * as the leader (time: not frozen; extent: no own window; cursor: shared), so links save and
 * restore with the maps. Science (field, level, storm) is never linked. */
export const LINK_KEYS = ["time", "extent", "cursor", "selection", "style"] as const;
export type LinkKey = typeof LINK_KEYS[number];
export const LINK_NAMES: Record<LinkKey, string> = {
  time: "Time", extent: "Extent", cursor: "Cursor", selection: "Selections", style: "Colour scales",
};
/** links[key][view id] = group name; a view missing from links[key] is independent for it. */
export type Links = Record<LinkKey, Record<string, string>>;

export function mapLinks(items: Panel[], layer: (index:number)=>Pick<Layer,"field"|"units"|"analysis">|undefined): Links {
  const links: Links = {time:{},extent:{},cursor:{},selection:{},style:{}};
  items.forEach((item,i)=>{
    if(item.timeGroup) links.time[i]=item.timeGroup;
    else if(item.hold===undefined) links.time[i]="A";
    if(item.extentGroup) links.extent[i]=item.extentGroup;
    else if(!item.view) links.extent[i]="A";
    if(item.cursor!==false) links.cursor[i]=item.cursor??"A";
    links.selection[i]=item.selectionGroup??"A";
    const group=i===0?"A":item.scaleGroup;
    const fill=layer(i);
    if(group && fill && !fill.analysis && fill.field===item.field)
      links.style[i]=JSON.stringify([group,fill.field,fill.units]);
  });
  return links;
}

/** The views that change when view id changes this kind of link (not id itself). */
export function partners(links: Links, key: LinkKey, id: string): string[] {
  const g = links[key][id];
  return g === undefined ? [] : Object.keys(links[key]).filter(v => v !== id && links[key][v] === g);
}

/** "Time: map 1, map 3 · Extent: independent …" for the selected map. */
export function summary(links: Links, id: string, name: (id: string) => string) {
  return LINK_KEYS.map(k => {
    const p = partners(links, k, id);
    return `${LINK_NAMES[k]}: ${links[k][id] === undefined ? "independent" : p.length ? p.map(name).join(", ") : "no other map"}`;
  }).join(" · ");
}
