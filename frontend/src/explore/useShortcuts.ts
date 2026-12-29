import { useEffect, useEffectEvent } from "react";
import { redo, undo } from "./history";
import { zoomKey } from "./plotZoom";
import type { useUndo } from "./useUndo";

/** The page's keys (Help lists them); a focused map has its own (App's onKey). */
export function useShortcuts({ travel, inspect, openHelp, hide, clean, step, nt, play, level, selected, navigate }: {
  travel: ReturnType<typeof useUndo>["travel"]; inspect: () => void; openHelp: (open: boolean) => void;
  hide: (on: boolean) => void; clean: boolean; step: (dt: number) => void; nt: number; play: () => void;
  level: (dk: number, index: number) => void; selected: number; navigate: (factor: number) => void;
}) {
  // On the window: closing the focused view leaves the focus on the page, and undo must still work.
  const onShortcut=useEffectEvent((e:KeyboardEvent)=>{
    if(e.defaultPrevented || document.querySelector("dialog[open]")) return;
    const at=e.target instanceof Element?e.target:document.body, mod=e.ctrlKey||e.metaKey;
    const typing=at.closest("textarea,[contenteditable],input:not([type=checkbox],[type=radio],[type=range],[type=color])");
    const key=e.key.toLowerCase();
    if(mod && !e.altKey && !typing && (key==="z" || key==="y")) { // (a text box keeps its own undo)
      e.preventDefault();
      travel(key==="y" || e.shiftKey?redo:undo);
      return;
    }
    if(at.closest("input,select,textarea,[contenteditable]")) return;
    if(e.key==="Escape" && !at.closest(".map")) inspect();
    if(mod || e.altKey) return;
    if(e.key==="?") {e.preventDefault();openHelp(true);return;}
    if(key==="h" && !e.repeat) hide(!clean);
    if(at.closest(".inspector,.soundings")) return;
    // A focused map handles these itself (and its own panel's level); elsewhere use the selected map.
    const f=zoomKey(e), k={ArrowLeft:()=>step(-1),ArrowRight:()=>step(1),Home:()=>step(-nt),End:()=>step(nt),
      ...!at.closest("button,summary,a") && {" ":()=>{if(!e.repeat) play();}}, // (a focused button keeps Space for itself)
      ArrowUp:()=>level(1,selected),ArrowDown:()=>level(-1,selected)}[e.key] ?? (f===undefined?undefined:()=>navigate(f));
    if(k) {e.preventDefault();k();}
  });
  useEffect(()=>{
    const handle=(e:KeyboardEvent)=>onShortcut(e);
    window.addEventListener("keydown",handle);
    return ()=>window.removeEventListener("keydown",handle);
  },[]);
}
