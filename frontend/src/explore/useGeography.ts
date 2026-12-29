import { useEffect, useState } from "react";
import { fetchGeo, restoreStyle, type GeoContext, type GeoStyle } from "../shared/geoContext";

/** Offline geographic context: read once per dataset; the style is a browser preference. */
export function useGeography(source: string) {
  const [geo,setGeo]=useState<{data?:GeoContext;error?:string;attempt:number}>({attempt:0});
  const [geoStyle,setGeoStyle]=useState<GeoStyle|null>(null);
  useEffect(()=>{
    const ctrl=new AbortController();
    fetchGeo(source,ctrl.signal).then(data=>{
      let saved:unknown;
      try{saved=JSON.parse(localStorage.getItem("atmo3d.geography")??"null");}catch{saved=null;}
      setGeo(g=>({...g,data,error:undefined}));setGeoStyle(restoreStyle(data,saved));
    }).catch(e=>{if(!ctrl.signal.aborted) setGeo(g=>({...g,error:String(e)}));});
    return ()=>ctrl.abort();
  },[source,geo.attempt]);
  const styleGeography=(style:GeoStyle)=>{
    setGeoStyle(style);
    try{localStorage.setItem("atmo3d.geography",JSON.stringify(style));}catch{/* (this visit only) */}
  };
  const retryGeography=()=>setGeo(g=>({attempt:g.attempt+1}));
  const geoLayer=geo.data?.supported && geoStyle ? {data:geo.data,style:geoStyle} : undefined;
  return {geo,geoStyle,styleGeography,retryGeography,geoLayer};
}
