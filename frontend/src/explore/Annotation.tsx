import {useLayoutEffect,useRef} from "react";
import type {MapLabel} from "../shared/map";

export function Annotation({label,t,times,save,close}:{
  label:MapLabel;t:number;times:string[];save:(next:MapLabel)=>void;close:()=>void;
}) {
  const dialog=useRef<HTMLDialogElement>(null);
  useLayoutEffect(()=>{dialog.current!.showModal();},[]);
  return <dialog className="picker" ref={dialog} onCancel={close} aria-label="Map label">
    <form className="bar" onSubmit={e=>{
      e.preventDefault();
      const form=new FormData(e.currentTarget);
      const text=String(form.get("text")).trim();
      if(text) save({...label,text,t:form.get("single")?label.t??t:undefined});
    }}>
      <strong>Map label · Group {label.group??"A"} · {label.x.toFixed(2)}, {label.y.toFixed(2)} km</strong>
      <label>Text <input name="text" required pattern=".*\S.*" maxLength={100} defaultValue={label.text} autoFocus/></label>
      <label><input type="checkbox" name="single" defaultChecked={label.t!==undefined}/>
        Only at {times[label.t??t]} on the open run’s timeline</label>
      <button>Save label</button><button type="button" onClick={close}>Cancel</button>
    </form>
  </dialog>;
}
