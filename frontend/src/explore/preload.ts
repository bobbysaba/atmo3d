import { useEffect, useRef } from "react";
import { isDemo } from "../shared/api";

// Optional reads into the server's 3D cache. Foreground requests report errors.
export function preload(source:string,t:number,ahead:boolean,signal:AbortSignal,fields?:string) {
  if(document.hidden) return;
  const params=new URLSearchParams({source,t:String(t),ahead:String(ahead),...fields?{fields}:{}});
  if(isDemo()) return; // (a public demo refuses preloading)
  void fetch((fields?"api/preload?":"api/soundings/preload?")+params,{method:"POST",signal}).catch(()=>{});
}

export function usePreload(source:string,t:number|undefined,ahead:boolean,delay:number,fields?:string,current?:number) {
  const pending=useRef<{t:number; ctrl:AbortController} | undefined>(undefined);
  useEffect(()=>()=>{pending.current?.ctrl.abort(); pending.current=undefined;},[source]);
  useEffect(()=>{
    // A foreground request for the predicted output joins its in-flight volume read.
    if(pending.current && pending.current.t!==current) {
      pending.current.ctrl.abort();
      pending.current=undefined;
    }
    if(t===undefined) return;
    const timer=setTimeout(()=>{
      pending.current?.ctrl.abort();
      const ctrl=new AbortController();
      pending.current={t,ctrl};
      preload(source,t,ahead,ctrl.signal,fields);
    },delay);
    return ()=>clearTimeout(timer);
  },[source,t,ahead,delay,fields,current]);
}
