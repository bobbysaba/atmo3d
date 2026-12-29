import { useEffect, useRef } from "react";

/** A pinned snapshot of a view, kept beside the live one for comparison. */
export function PinnedReference({reference,hide,unpin}:{reference:{name:string;image:Blob};hide:()=>void;unpin:()=>void}) {
  const image=useRef<HTMLImageElement>(null);
  useEffect(()=>{
    if(!image.current) return;
    const url=URL.createObjectURL(reference.image);
    image.current.src=url;
    return ()=>URL.revokeObjectURL(url);
  },[reference]);
  return <aside className="pinned-reference" aria-label="Pinned image">
    <div className="bar"><strong>{reference.name} · snapshot</strong>
      <button onClick={hide}>Hide</button>
      <button onClick={unpin}>Unpin</button>
    </div>
    <img ref={image} alt={"Pinned "+reference.name}/>
  </aside>;
}
