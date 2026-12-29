import {useRef} from "react";

export function fraction(offset:number, room:number) {
  return Math.max(0,Math.min(1,offset/Math.max(1,room)));
}

// Relative positions keep the handle reachable as the map changes size.
export function Grip() {
  const grab=useRef([0,0]);
  return <span className="grip" title="Drag to move · double-click to reset" aria-hidden="true"
    onDoubleClick={e=>resetPosition(e.currentTarget.closest<HTMLElement>(".floating"))}
    onPointerDown={e=>{
      const panel=e.currentTarget.closest<HTMLElement>(".floating");
      if(!panel || e.button!==0)return;
      const r=panel.getBoundingClientRect();
      grab.current=[e.clientX-r.left,e.clientY-r.top];
      e.currentTarget.setPointerCapture(e.pointerId);
    }}
    onPointerMove={e=>{
      if(!e.currentTarget.hasPointerCapture(e.pointerId))return;
      const panel=e.currentTarget.closest<HTMLElement>(".floating");
      if(!panel)return;
      const r=panel.offsetParent!.getBoundingClientRect();
      panel.style.setProperty("--position-x",100*fraction(e.clientX-r.left-grab.current[0],r.width-panel.offsetWidth)+"%");
      panel.style.setProperty("--position-y",100*fraction(e.clientY-r.top-grab.current[1],r.height-panel.offsetHeight)+"%");
    }}>⠿</span>;
}

export function resetPosition(el:HTMLElement|null){
  el?.style.removeProperty("--position-x");
  el?.style.removeProperty("--position-y");
}

export function Tool({label,path,onClick,active,disabled}:{
  label:string;path:string;onClick:()=>void;active?:boolean;disabled?:boolean
}){
  return <button title={label} aria-label={label} aria-pressed={active} disabled={disabled}
    className={active?"active":""} onClick={onClick}>
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
      strokeLinecap="round" strokeLinejoin="round"><path d={path}/></svg><span>{label}</span>
  </button>;
}
