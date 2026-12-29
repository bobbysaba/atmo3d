import {useEffect,useState} from "react";
import {createPortal} from "react-dom";

// The task owner stays mounted even when its inspector is hidden.
export function Activity({label,done,total,cancel,stopLabel="Cancel",running=true}:{
  label:string;done?:number;total?:number;cancel?:()=>void;stopLabel?:string;running?:boolean;
}){
  const [start]=useState(Date.now);
  const [elapsed,tick]=useState(0);
  const [host,setHost]=useState<HTMLElement|null>(null);
  useEffect(()=>setHost(document.getElementById("activity")),[]);
  useEffect(()=>{
    if(!running)return;
    const id=setInterval(()=>tick(Math.floor((Date.now()-start)/1000)),1000);
    return ()=>clearInterval(id);
  },[start,running]);
  return host && createPortal(<div className="activity-item">
    {running&&<progress aria-label={label} value={done} max={total}/>}
    <span>{label}{running&&" · "+elapsed+" s"}</span>
    {cancel&&<button type="button" aria-label={stopLabel+" · "+label} onClick={cancel}>{stopLabel}</button>}
  </div>,host);
}
