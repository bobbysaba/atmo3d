import {useRef,useState} from "react";
import type {Analysis,RunInfo} from "../shared/api";

export function tokenAt(text:string,caret:number) {
  const prefix=text.slice(0,caret).match(/[a-zA-Z_]\w*$/)?.[0]??"";
  return {prefix,start:caret-prefix.length,end:caret+(text.slice(caret).match(/^\w*/)?.[0].length??0)};
}

export function sampleCount(first:number,last:number,every:number){
  return Number.isSafeInteger(every)&&every>0&&first>=0&&last>=first?1+Math.floor((last-first)/every):0;
}

export function swathRange(first:number,last:number,every:number) {
  if(first<0 || last<0) return {error:"Choose available start and through outputs."};
  if(last<first) return {error:"Through must be at or after Start."};
  const count=sampleCount(first,last,every);
  if(!count) return {error:"Stride must be a positive whole number of outputs."};
  return {count,final:first+(count-1)*every};
}

export function FillAnalysis({run,t,value,apply,controls}:{controls:React.ReactNode;run:RunInfo;t:number;value?:Analysis;apply:(a?:Analysis)=>void}) {
  const input=useRef<HTMLInputElement>(null);
  const [text,write]=useState(value?.expr??"");
  const [caret,move]=useState(0);
  const [op,choose]=useState<string>(value?.reduce?.op??(value?"":"max"));
  const [first,from]=useState(value?.reduce?run.times.indexOf(value.reduce.t0):0);
  const [through,to]=useState(value?.reduce?run.times.indexOf(value.reduce.t1):undefined);
  const last=through??t;
  const [every,stride]=useState(String(value?.reduce?.every??1));
  const [resultUnits,setUnits]=useState(value?.units??"");
  const range=swathRange(first,last,Number(every));
  const expr=text.trim(),units=expr?resultUnits.trim():"";
  const reduce=op?{op:op as NonNullable<Analysis["reduce"]>["op"],t0:run.times[first],
    t1:run.times[last],every:Number(every)}:undefined;
  const applied=value?.reduce;
  const changed=value && (expr!==value.expr || units!==value.units || reduce?.op!==applied?.op ||
    reduce?.every!==applied?.every || reduce?.t0!==applied?.t0 || reduce?.t1!==applied?.t1);
  const invalid=op?!range.count:!expr;
  const {prefix,start,end}=tokenAt(text,caret);
  const matches=prefix?run.fields.filter(f=>f.name.toLowerCase().startsWith(prefix.toLowerCase()) &&
    f.name!==prefix && /^[A-Za-z_]\w*$/.test(f.name)).slice(0,8):[];
  return <details className="layer analysis" open>
    <summary>Swath &amp; expression</summary>
    {value && <div className="stack" style={{overflowWrap:"anywhere"}}>
      <strong>Requested · {applied ? applied.op+" swath" : "Single output"}</strong>
      <div>{value.expr || "Base fill"} {value.units}</div>
      {applied && <div>{run.time_labels[run.times.indexOf(applied.t0)]} through {run.time_labels[run.times.indexOf(applied.t1)]} · stride {applied.every} · {swathRange(run.times.indexOf(applied.t0),run.times.indexOf(applied.t1),applied.every).count??"—"} sampled</div>}
      <button className="primary-action" type="button" onClick={()=>apply()}>Return to instantaneous fill</button>
    </div>}
    <div className="layer"><strong>Base fill</strong>{controls}</div>
    <form onSubmit={e=>{
      e.preventDefault();
      if(!invalid) apply({expr,units,reduce});
    }}>
      <strong>{changed?"Draft · changes not applied":value?"Edit request":"Draft · not applied"}</strong>
      <label>Operation<select value={op} onChange={e=>choose(e.target.value)}>
        <option value="">Single output · expression</option>
        <optgroup label="Swath over time">
        <option value="max">Maximum</option><option value="min">Minimum</option>
        <option value="mean">Mean</option><option value="sum">Sum</option>
        </optgroup>
      </select></label>
      {op && <>
        <small>{expr?"The swath uses the expression at each sampled output.":"Use the base fill directly. For peak values, select Maximum and compute the swath."}</small>
        {(["start","end"] as const).map((name,i)=><label key={name}>{i?"Through":"Start"}
          <select value={i?through??"follow":first} onChange={e=>i?to(e.target.value==="follow"?undefined:+e.target.value):from(+e.target.value)}>
            {!!i && <option value="follow">Current · {run.time_labels[t]}</option>}
            {run.times.map((time,j)=><option key={time} value={j}>{run.time_labels[j]}</option>)}
          </select></label>)}
        <small>{through===undefined?"Through follows the timeline until submission.":"Through stays fixed as you step. Choose Current to follow the timeline."} Submitted ranges stay fixed.</small>
        <button type="button" onClick={()=>{from(0);to(run.times.length-1);}}>Full simulation</button>
        <label>Stride <input type="number" min="1" required value={every} onChange={e=>stride(e.target.value)}/> outputs</label>
        {range.count ? <strong>{run.time_labels[first]} through {run.time_labels[last]} inclusive · {range.count} sampled · Last sample {run.time_labels[range.final]}</strong>
          : <span role="alert">{range.error}</span>}
        <small>Ground-relative, placed at the displayed output. Each finite sample has equal weight. Sum is not a time integral.</small>
      </>}
      <details open={!op || !!value?.expr} style={{overflowWrap:"anywhere"}}><summary>Custom expression {expr?"· "+expr:op?"(optional)":"(required)"}</summary>
      {!op && <small>Evaluate at the displayed output only. Step the timeline to change the output.</small>}
      <label>Expression<input ref={input} value={text} maxLength={500} placeholder="2 * w"
        onChange={e=>write(e.target.value)} onSelect={e=>move(e.currentTarget.selectionStart??0)}/></label>
      {matches.map(f=><button type="button" key={f.name} onClick={()=>{
        const next=start+f.name.length;
        write(text.slice(0,start)+f.name+text.slice(end));
        requestAnimationFrame(()=>{input.current?.focus();input.current?.setSelectionRange(next,next);});
      }}>{f.name} · {f.units}</button>)}
      <small>Use display units. Try abs(w) or layer_max(w, 0, 3).</small>
      <label>Result units<input name="units" maxLength={64} value={resultUnits} onChange={e=>setUnits(e.target.value)} disabled={!text.trim()}/></label>
      </details>
      <button className="primary-action" disabled={invalid}>{op?"Compute swath":"Apply expression"}</button>
    </form>
  </details>;
}
