import {useLayoutEffect, useRef, useState, type ReactNode} from "react";

export function share(value:number) {
  return Math.min(80, Math.max(20, value));
}

export function Divider({label, stacked, size, change, reset, maximize}:{
  label:string; stacked:boolean; size:number; change:(value:number)=>void;
  reset:()=>void; maximize?:(side:number)=>void;
}) {
  const start=useRef({at:0,size:0,span:1});
  const axis=stacked?"clientY":"clientX";
  return <div className="divider" data-stacked={stacked}>
    <div role="separator" tabIndex={0} aria-label={label+" size"}
      aria-orientation={stacked?"horizontal":"vertical"} aria-valuemin={20} aria-valuemax={80}
      aria-valuenow={Math.round(size)} title="Drag or use arrow keys to resize · Double-click to reset"
      onDoubleClick={reset}
      onPointerDown={e=>{
        if(e.button!==0 || !e.isPrimary)return;
        const bar=e.currentTarget.parentElement!, parent=bar.parentElement!;
        const extent=stacked?"clientHeight":"clientWidth";
        start.current={at:e[axis],size,span:Math.max(1,parent[extent]-bar[extent])};
        e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onPointerMove={e=>{
        if(!e.currentTarget.hasPointerCapture(e.pointerId))return;
        const {at,size,span}=start.current;
        change(share(size+100*(at-e[axis])/span));
      }}
      onKeyDown={e=>{
        const delta=e.key===(stacked?"ArrowUp":"ArrowLeft")?5:e.key===(stacked?"ArrowDown":"ArrowRight")?-5:0;
        if(delta)change(share(size+delta));
        else if(e.key==="Home")reset();
        else return;
        e.preventDefault();
      }}/>
    {maximize && [1,-1].map(side=><button key={side} type="button"
      title={side===1?"Maximize soundings":"Maximize map"}
      onClick={()=>maximize(side)}>{stacked?(side===1?"▴":"▾"):(side===1?"◂":"▸")}</button>)}
  </div>;
}

export function SoundingSplit({children, sounding, picking, layout}:{
  children:ReactNode; sounding:ReactNode; picking:boolean; layout:number;
}) {
  const root=useRef<HTMLDivElement>(null);
  const [stacked,stack]=useState(false);
  const [sizes,setSizes]=useState({wide:57,narrow:55});
  const [full,maximize]=useState(0);
  useLayoutEffect(()=>{
    const observer=new ResizeObserver(([entry])=>stack(entry.contentRect.width<=1000));
    observer.observe(root.current!);
    return ()=>observer.disconnect();
  },[]);
  useLayoutEffect(()=>{setSizes({wide:57,narrow:55});maximize(0);},[layout]);
  useLayoutEffect(()=>{if(!sounding || picking)maximize(0);},[!!sounding,picking]);
  const key=stacked?"narrow":"wide", size=sizes[key];
  return <div ref={root} className="sounding-split" data-stacked={stacked} data-full={full}
    style={{"--sound-size":size+"%"} as React.CSSProperties}>
    {children}
    {sounding && (full ? <button className="restore-split" onClick={()=>maximize(0)}>Restore split</button> :
      <Divider label="Soundings" stacked={stacked} size={size} maximize={maximize}
        change={value=>setSizes({...sizes,[key]:value})}
        reset={()=>setSizes({...sizes,[key]:stacked?55:57})}/>)}
    {sounding}
  </div>;
}
