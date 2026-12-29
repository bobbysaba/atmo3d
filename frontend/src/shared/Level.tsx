import {memo} from "react";
import type {RunInfo} from "./api";
import {levelKm,levelMode,type Level as LevelValue} from "./level";

const HeightOptions=memo(function HeightOptions({z}:{z:number[]}){
  return <>{z.map((km,i)=><option key={i} value={i}>{km.toFixed(2)} km · L{i}</option>)}</>;
});

const near=(z:number[],km:number)=>z.reduce((b,v,i)=>Math.abs(v-km)<Math.abs(z[b]-km)?i:b,0);

/** The surface a layer is on: a model level (or sweep), a height, or the column's max or min (extremes). */
export function Level({run,k,set,name,extremes=true}:{run:Pick<RunInfo,"z"|"nk"|"terrain">;k:LevelValue;set:(k:LevelValue)=>void;name:string;extremes?:boolean}){
  const mode=levelMode(k), {z,nk}=run;
  const change=(next:string)=>{
    const km=levelKm(k,z)??1;
    set(next==="level"?(z?near(z,km):0):next==="max"||next==="min"?next:Number(km.toFixed(2))+next);
  };
  return <div className="level-choice">
    <select aria-label={name+" surface"} value={mode} onChange={e=>change(e.target.value)}>
      <option value="level">{z?"Model level":"Sweep"}</option>
      <option value="km">{z?"Height AGL":"Height"}</option>
      {z && run.terrain && <option value="msl">Height MSL</option>}
      {extremes && <><option value="max">Column max</option><option value="min">Column min</option></>}
    </select>
    {typeof k==="number" && <input aria-label={name+(z?" model level":" sweep")} type="number" min={0} max={nk-1} value={k}
      onChange={e=>set(Math.max(0,Math.min(nk-1,Math.trunc(Number(e.target.value)))))}/>}
    {typeof k==="number" && z && <select aria-label={name+" height"} value={k} onChange={e=>set(+e.target.value)}>
      <HeightOptions z={z}/>
    </select>}
    {(mode==="km"||mode==="msl") && <label><input key={k} aria-label={name+" height in km"} type="number" min={0} max={999} step="any" defaultValue={levelKm(k)}
      onKeyDown={e=>{if(e.key==="Enter") {e.preventDefault();e.currentTarget.blur();}}}
      onBlur={e=>{
        const km=e.currentTarget.valueAsNumber;
        if(!(km>=0 && km<1000)) {e.currentTarget.value=String(levelKm(k));return;}
        if(km!==levelKm(k)) set(Number(km.toFixed(3))+mode);
      }}/> km</label>}
  </div>;
}
