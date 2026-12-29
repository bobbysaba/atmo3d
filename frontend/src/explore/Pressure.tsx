import {Activity} from "./Activity";
import {useEffect, useRef, useState} from "react";
import type {RunInfo} from "../shared/api";

type Status = {description:string; solver:string; writable:boolean; capacity:number};

type Batch = {done:number;total:number;reused:number;failed?:number};

export function pressureProgress({done,total,reused,failed}:Batch) {
  if(total===1 && failed!==undefined) return {label:""};
  return total===1 ? {label:done?(reused?"Reused":"Solved"):"Solving"} :
    {done,total,label:done+"/"+total+" complete · "+reused+" reused"};
}

export function Pressure({run,t,start,redraw,visible}:{visible:boolean;run:RunInfo;t:number;start:()=>void;redraw:()=>void}) {
  const [open,setOpen]=useState(false);
  const [status,setStatus]=useState<Status>();
  const [mode,setMode]=useState("current");
  const [first,setFirst]=useState(t);
  const [last,setLast]=useState(run.times.length-1);
  const [write,setWrite]=useState(false);
  const [redo,setRedo]=useState(false);
  const [busy,setBusy]=useState(false);
  const [message,setMessage]=useState("");
  const [batch,setBatch]=useState<Batch>();
  const [stopping,setStopping]=useState(false);
  const [statusError,setStatusError]=useState("");
  const [retry,refresh]=useState(0);
  const stop=useRef(false);
  const url="api/pressure?source_id="+run.source+"&t=";
  const from=mode==="current"?t:mode==="all"?0:first;
  const to=mode==="current"?t:mode==="all"?run.times.length-1:last;
  const count=to-from+1;
  useEffect(()=>()=>{stop.current=true;},[]);
  useEffect(()=>{
    if(!visible || !open || busy) return;
    const ctrl=new AbortController();
    setStatus(undefined); setStatusError("");
    fetch(url+from,{signal:ctrl.signal}).then(async r=>{
      const data=await r.json();
      if(!r.ok) throw Error(data.detail);
      if(!ctrl.signal.aborted) setStatus(data);
    }).catch(e=>{if(!ctrl.signal.aborted) setStatusError(String(e));});
    return ()=>ctrl.abort();
  },[visible,open,busy,url,from,retry]);

  function stopBatch(){
    stop.current=true;
    setStopping(true);
  }
  async function compute() {
    if(write && !window.confirm("Write pressure and acceleration fields into "+run.path+
      " ("+count+" outputs)? This can replace existing decomposition values.")) return;
    start(); stop.current=false; setStopping(false); setBusy(true);
    let done=0, reused=0;
    setBatch({done,total:count,reused});
    try {
      for(let i=from;i<=to && !stop.current;i++) {
        setMessage(run.time_labels[i]+(write?" · Writes on":" · Writes off"));
        const r=await fetch(url+i+"&write="+write+"&redo="+redo,{method:"POST"});
        const data=await r.json();
        if(!r.ok) throw Error(data.detail);
        if(data.reused) reused++;
        done++;
        setBatch({done,total:count,reused});
      }
      setMessage((done<count?"Stopped":"Complete")+" · "+run.time_labels[from]+
        (done>1?" – "+run.time_labels[from+done-1]:""));
    } catch(e) {
      const failed=from+done;
      setBatch({done,total:count,reused,failed});
      setMessage("Failed at "+run.time_labels[failed]+" · "+String(e));
      setWrite(false); setRedo(false);
      setMode("range"); setFirst(failed); setLast(failed);
    }
    finally {setBusy(false);redraw();}
  }

  if(!run.capabilities.pdecomp) return <details className="pressure">
    <summary>Pressure decomposition · unavailable</summary>
    <p>{run.pressure_error || "The configured solver cannot process this run."}</p>
  </details>;

  const options=open && mode==="range" && run.time_labels.map((label,i)=><option key={i} value={i}>{label}</option>);
  const progress=batch && pressureProgress(batch);
  const summary=(busy && stopping?"Stopping after ":"")+message+(progress?.label?" · "+progress.label:"");
  const canStop=batch && batch.done+1<batch.total;
  return <details className="pressure" onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary>Pressure decomposition</summary>
    {progress && <Activity key={busy?"running":"result"} label={"Pressure · "+summary} running={busy}
      done={progress.done} total={progress.total}
      cancel={busy?(stopping || !canStop?undefined:stopBatch):()=>setBatch(undefined)}
      stopLabel={busy?"Stop after this output":"Dismiss"}/>}
    {open && <div className="stack" style={{display:"grid",gridTemplateColumns:"minmax(0,1fr)",gap:8,overflowWrap:"anywhere"}}>
      {batch && <strong role="status">{summary}</strong>}
      {statusError && <div role="alert">{statusError} <button onClick={()=>refresh(n=>n+1)}>Retry status</button></div>}
      {status && !busy && <div>{status.solver} · {run.time_labels[from]} · {status.description}</div>}
      <label>Compute<select disabled={busy} value={mode} onChange={e=>setMode(e.target.value)}>
        <option value="current">Current time</option><option value="range">Time range</option>
        <option value="all">Full simulation</option>
      </select></label>
      {mode==="range" && <>
        <label>From<select disabled={busy} value={first} onChange={e=>setFirst(+e.target.value)}>{options}</select></label>
        <label>Through<select disabled={busy} value={last} onChange={e=>setLast(+e.target.value)}>{options}</select></label>
      </>}
      <label><input type="checkbox" disabled={busy} checked={redo} onChange={e=>setRedo(e.target.checked)}/>Recompute existing results</label>
      <label><input type="checkbox" disabled={busy || (!status?.writable && !write)} checked={write}
        onChange={e=>setWrite(e.target.checked)}/>Write to output files</label>
      {!busy && count>0 && <strong>{run.time_labels[from]}{count>1?" through "+run.time_labels[to]+" · "+count+" outputs":""}
        {write?" · Writes on":" · Writes off"}</strong>}
      {status && !busy && <>
        {!write && <small>Memory holds the last {status.capacity} computed outputs. Refresh clears them.
          {count>status.capacity && " Shorten the range to fit memory."}</small>}
        {!status.writable && <small>Writes disabled or starting output read-only.</small>}
        {write && <small>Existing fields may be replaced. Each output must allow writes.</small>}
      </>}
      {busy ? canStop && <button disabled={stopping} onClick={stopBatch}>
        {stopping?"Stopping after this output…":"Stop after this output"}</button> :
        <button className="primary-action" disabled={!status || count<1 || (write?!status.writable:count>status.capacity)}
          onClick={compute}>{count<1?"Through must be at or after From":batch?.failed===from && count===1?
            "Retry selected output":"Compute · "+count}</button>}
    </div>}
  </details>;
}
