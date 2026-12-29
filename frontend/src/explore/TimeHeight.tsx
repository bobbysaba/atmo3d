import {useEffect,useMemo,useRef,useState} from "react";
import type {RunInfo} from "../shared/api";

type Samples=(number|null)[];

export function edges(axis:number[]) {
  if(axis.length===1) return [0,1];
  const mid=axis.slice(1).map((v,i)=>(v+axis[i])/2);
  const start=2*axis[0]-mid[0],end=2*axis.at(-1)!-mid.at(-1)!;
  return [0,...mid.map(v=>(v-start)/(end-start)),1];
}

/** The cell of a 0–1 axis with these edges that a fraction falls in. */
export function cell(edge:number[],f:number) {
  const i=edge.findIndex(e=>e>f);
  return i<0?edge.length-2:Math.max(0,i-1);
}

function scale(rows:Samples[],signed=false) {
  let lo=Infinity,hi=-Infinity;
  for(const row of rows) for(const v of row) if(v!==null) {
    lo=Math.min(lo,v);hi=Math.max(hi,v);
  }
  if(!isFinite(lo)) return null;
  const max=Math.max(Math.abs(lo),Math.abs(hi));
  return signed?{lo:-max,hi:max,colors:["#2166ac","#f7f7f7","#b2182b"]}:
    {lo,hi,colors:["#440154","#3b528b","#21918c","#5ec962","#fde725"]};
}

function Heat({label,row,range,x,y,t,k,read,go}:{read:(t:number,k:number)=>string;go?:(t:number,k:number)=>void;label:string;row:Samples;range:ReturnType<typeof scale>;
  x:number[];y:number[];t:number;k:number}) {
  const canvas=useRef<HTMLCanvasElement>(null);
  const nk=y.length-1;
  const [over,setOver]=useState<[number,number]>();
  const at=(e:React.PointerEvent|React.MouseEvent):[number,number]=>{
    const r=e.currentTarget.getBoundingClientRect();
    return [cell(x,(e.clientX-r.left)/r.width),cell(y,1-(e.clientY-r.top)/r.height)];
  };
  const [a,b]=over??[t,k];
  useEffect(()=>{
    const ctx=canvas.current?.getContext("2d");
    if(!ctx || !range) return;
    const {width:w,height:h}=ctx.canvas;
    ctx.clearRect(0,0,w,h);
    const gradient=ctx.createLinearGradient(0,0,256,0);
    range.colors.forEach((c,i)=>gradient.addColorStop(i/(range.colors.length-1),c));
    ctx.fillStyle=gradient;
    ctx.fillRect(0,0,256,1);
    const lut=ctx.getImageData(0,0,256,1).data;
    ctx.clearRect(0,0,w,h);
    row.forEach((v,i)=>{
      if(v===null) return;
      const a=Math.floor(i/nk),b=i%nk;
      const n=range.hi===range.lo?128:Math.round(255*(v-range.lo)/(range.hi-range.lo));
      ctx.fillStyle="rgb("+lut[4*n]+","+lut[4*n+1]+","+lut[4*n+2]+")";
      const left=Math.round(w*x[a]),bottom=Math.round(h*y[b]);
      ctx.fillRect(left,h-bottom,Math.round(w*x[a+1])-left,bottom-Math.round(h*y[b+1]));
    });
  },[row,range,x,y,nk]);
  if(!range) return <div>{label} · No valid samples</div>;
  return <div>{label} · {row[a*nk+b]?.toPrecision(5)??"Missing"} · {read(a,b)}
    <div style={{position:"relative",cursor:go?"pointer":undefined}} title={go && "Click to show this output and level"}
      onPointerMove={e=>setOver(at(e))} onPointerLeave={()=>setOver(undefined)} onClick={e=>go?.(...at(e))}>
      <canvas ref={canvas} width={900} height={360} role="img" aria-label={label+" by model height and time"}
        style={{display:"block",width:"100%"}}/>
      <div style={{position:"absolute",left:50*(x[t]+x[t+1])+"%",top:0,bottom:0,borderLeft:"1px dashed white"}}/>
      <div style={{position:"absolute",bottom:50*(y[k]+y[k+1])+"%",left:0,right:0,borderTop:"1px dashed white"}}/>
    </div>
    <small style={{display:"flex",alignItems:"center",gap:6}}>{range.lo.toPrecision(3)}
      <span style={{flex:1,height:8,background:"linear-gradient(to right,"+range.colors.join(",")+")"}}/>
      {range.hi.toPrecision(3)}</small>
  </div>;
}

export function TimeHeight({run,t,a,b,values,operation,go}:{go?:(t:number)=>void;run:RunInfo;t:number;a:Samples;b?:Samples;values?:Samples;operation?:string}) {
  const [k,select]=useState(0);
  const z=run.z!;
  const x=useMemo(()=>edges(run.times),[run.times]);
  const y=useMemo(()=>edges(z),[z]);
  const raw=useMemo(()=>scale(b?[a,b]:[a]),[a,b]);
  const delta=useMemo(()=>values?scale([values],true):null,[values]);
  const axes={x,y,t,k,read:(t:number,k:number)=>run.time_labels[t]+" · "+z[k].toFixed(2)+" km",
    go:go && ((t:number,k:number)=>{select(k);go(t);})};
  const rows=b && values?[a,b,values]:[a];
  const profile=rows.map(row=>row.slice(t*z.length,(t+1)*z.length));
  return <>
    <label>Probe level {k} · {z[k].toFixed(2)} km
      <input type="range" min={0} max={run.nk-1} value={k} onChange={e=>select(+e.target.value)}/>
    </label>
    <small>Model heights {z[0].toFixed(2)}–{z.at(-1)!.toFixed(2)} km ↑ · {b?"A time":"Time"} {run.time_labels[0]}–{run.time_labels.at(-1)} →</small>
    <Heat {...axes} label={b?"A":"Value"} row={a} range={raw}/>
    {b && values && operation && <><Heat {...axes} label="B" row={b} range={raw}/>
    <Heat {...axes} label={operation} row={values} range={delta}/></>}
    <details><summary>Vertical profile · {run.time_labels[t]}</summary>
      <small>Finite levels · {profile.map(row=>row.filter(v=>v!==null).length+"/"+z.length).join(" · ")}</small>
      {raw && <svg viewBox="0 0 300 160" role="img" aria-label="Vertical profile at the displayed time" style={{width:"100%",fill:"currentColor",fontSize:11}}>
        <path d="M48 10V140H290" stroke="currentColor" fill="none"/>
        <text x="0" y="14">{z.at(-1)!.toFixed(2)}</text><text x="0" y="140">{z[0].toFixed(2)}</text>
        <text x="0" y="76">km</text>
        <text x="48" y="155">{raw.lo.toPrecision(3)}</text><text x="290" y="155" textAnchor="end">{raw.hi.toPrecision(3)}</text>
        {profile.slice(0,2).map((row,j)=>{
          const x=(v:number)=>raw.hi===raw.lo?169:48+242*(v-raw.lo)/(raw.hi-raw.lo);
          const y=(i:number)=>140-130*(z[i]-z[0])/(z.at(-1)!-z[0]||1);
          return <g key={j} color={j?"currentColor":"var(--cyan)"}>
            <path fill="none" stroke="currentColor" strokeDasharray={j?"5 3":undefined}
              d={row.map((v,i)=>v===null?"":(row[i-1]==null?"M":"L")+x(v)+" "+y(i)).join(" ")}/>
            {row.map((v,i)=>v!==null && row[i-1]==null && row[i+1]==null &&
              <circle key={i} cx={x(v)} cy={y(i)} r="2" fill="currentColor"/>)}
          </g>;
        })}
      </svg>}
      {b && <small>A solid · B dashed · change shown separately in the table</small>}
      <div style={{overflowX:"auto"}} tabIndex={0}><table><thead><tr><th>km</th><th>{b?"A":"Value"}</th>{b && <><th>B</th><th>Change</th></>}</tr></thead>
        <tbody>{z.map((height,i)=>{
          return <tr key={i}><th scope="row">{height.toFixed(3)}</th>
            {profile.map((row,j)=><td key={j}>{row[i]?.toPrecision(4)??"—"}</td>)}</tr>;
        })}</tbody>
      </table></div>
    </details>
  </>;
}
