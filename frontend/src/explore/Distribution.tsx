import {useState} from "react";

export type Summary={
  n:number; mean:number; std:number; lo:number; hi:number; span:number[];
  quartiles:number[]; whiskers:number[]; edges:number[]; counts:number[]; density:number[]; cdf:number[];
};

const fmt=(v:number)=>Number(v.toPrecision(4)).toString();

export const plotKinds=["Histogram","Box plot","Violin","Cumulative"];
export function Distribution({data:d,selected,change}:{data:Summary;selected?:string;change?:(kind:string)=>void}) {
  const [local,setKind]=useState("Histogram");
  const kind=selected??local;
  if(!d.n) return <p>No valid cells matched the selection.</p>;
  const [a,b]=kind==="Histogram"?[d.edges[0],d.edges[d.counts.length]]:d.span, [q1,median,q3]=d.quartiles, [left,right]=d.whiskers;
  const x=(v:number)=>30+250*(v-a)/(b-a);
  const peak=Math.max(...d.counts), maxDensity=Math.max(...d.density);
  const violin=d.density.map((v,i)=>[30+250*(i+.5)/d.density.length,43*v/maxDensity]);
  const cumulative=kind==="Cumulative";
  const vertical=cumulative || kind==="Histogram";
  return <>
    <label>Plot<select value={kind} onChange={e=>(change??setKind)(e.target.value)}>
      {plotKinds.map(k=><option key={k}>{k}</option>)}
    </select></label>
    <svg viewBox="0 0 300 145" role="img" aria-label={kind}
      style={{display:"block",width:"100%",fill:"currentColor",fontSize:11}}>
      <path d="M30 10V116H280" stroke="var(--dim)" fill="none"/>
      <text x="30" y="133">{fmt(a)}</text><text x="280" y="133" textAnchor="end">{fmt(b)}</text>
      {vertical && <>
        <text x="2" y="10">{cumulative?"100%":fmt(peak)+" cells"}</text>
        <text x="24" y="116" textAnchor="end">0</text>
      </>}
      {kind==="Histogram" && d.counts.map((n,i)=>{
        const h=100*n/peak, w=250/d.counts.length;
        return <rect key={i} x={30+i*w} y={116-h} width={w-.3} height={h} fill="var(--cyan)">
          <title>{fmt(d.edges[i])} to {fmt(d.edges[i+1])} · {n} cells</title>
        </rect>;
      })}
      {cumulative && <path stroke="var(--cyan)" fill="none" strokeWidth="2"
        d={d.cdf.map((v,i)=>i===0?"M30 116":v===d.cdf[i-1]?"":"H"+(30+250*i/(d.cdf.length-1))+"V"+(116-100*v)).join("")+"H280"}/>}
      {kind==="Violin" && <polygon fill="var(--cyan)" opacity=".7"
        points={[...violin.map(([u,v])=>[u,64-v]),...violin.reverse().map(([u,v])=>[u,64+v])].join(" ")}/>}
      {kind==="Box plot" && <g stroke="var(--cyan)">
        <path d={`M${x(left)} 54v20m0 -10H${x(right)}m0 -10v20`}/>
        <rect x={x(q1)} y="42" height="44" width={x(q3)-x(q1)} fill="var(--navy)"/>
      </g>}
      {!vertical && <line x1={x(median)} x2={x(median)} y1="38" y2="90" stroke="currentColor" strokeWidth="2"/>}
    </svg>
    <div>{d.n.toLocaleString()} cells · Mean {fmt(d.mean)} · SD {fmt(d.std)}</div>
    <div>Min {fmt(d.lo)} · Median {fmt(median)} · Max {fmt(d.hi)}</div>
    <div>Q1 {fmt(q1)} · Q3 {fmt(q3)}</div>
    {kind==="Box plot" && <div>Tukey whiskers · {fmt(left)} to {fmt(right)}</div>}
    {cumulative && <div>Percentage at or below each value</div>}
  </>;
}
