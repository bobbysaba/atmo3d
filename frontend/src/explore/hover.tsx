// The readout under the pointer, kept outside React state: a pointer move renders only the
// marks and texts that show it, not the whole app.
import { useSyncExternalStore, type ReactNode } from "react";

export type Hover = { in3D?:boolean; z?:number; // (in3D: the pointer is over the 3D view)
 sectionMap?:number; x: number; y: number; text: string } | null;

export class HoverStore {
  private value: Hover = null;
  private listeners = new Set<()=>void>();
  get = () => this.value;
  set = (next: Hover) => {
    if (next === this.value) return;
    this.value = next;
    this.listeners.forEach(f => f());
  };
  subscribe = (f: ()=>void) => {
    this.listeners.add(f);
    return () => {this.listeners.delete(f);};
  };
}

/** Draws its children again whenever the pointer's readout changes. */
export function Hovered({store,children}:{store:HoverStore;children:(hover:Hover)=>ReactNode}) {
  return children(useSyncExternalStore(store.subscribe,store.get,store.get));
}
