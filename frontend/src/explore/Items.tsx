import { isDemo } from "../shared/api";
import "./items.css";

export type Item = {
  kind: string;
  key: string;
  label: string;
  color: string;
  actions?: {label:string;run:()=>void}[];
  figure?: () => void;
  remove: () => void;
  focus: () => void;
};

export function Items({items}: {items: Item[]}) {
  if (!items.length) return null;
  return <ul className="explore-items" aria-label="Explore items">
    {items.map(({kind,key,label,color,focus,figure,actions,remove}) => {
      const name = kind+" "+label;
      return <li key={kind+":"+key}>
        <button type="button" onClick={focus} aria-label={"Focus "+name} title={name}>
          <span aria-hidden="true" style={{backgroundColor:color}}/>
          <span>{label}</span>
        </button>
        {actions?.map(({label,run})=><button key={label} type="button" onClick={run}
          aria-label={label+" · "+name}>{label}</button>)}
        {figure && !isDemo() && <button type="button" onClick={figure} aria-label={"Send "+name+" to Figures"}>To Figures</button>}
        <button type="button" onClick={remove} aria-label={"Remove "+name} title={"Remove "+name}>×</button>
      </li>;
    })}
  </ul>;
}
