import {hasVolumes,windList,type MapQuery,type RunInfo} from "../shared/api";
import {restore,settings} from "./explore";
import {applyGroup,groupOf,type LayerGroup} from "./layerGroups";
import {sceneDefaults,surfaces} from "../shared/Layers";
import {MAX_PANELS,closePanel,loadLayout,panels,panelQuery,saveLayout,splitPanel,updatePanel,validLayout,workspace,type Workspace} from "./workspace";

type Run=Pick<RunInfo,"fields"|"refl"|"contour"|"z"|"nk"|"times"|"model"|"path"|"wind_frames"|"vectors"|"scene_layers">;

export function reusableLayout(w:Workspace,q:MapQuery,run:Run,science:boolean) {
  const maps=w.ids.length;
  const layout={atmo3d_layout:1,maps,layout:saveLayout(w)};
  if(!science) return layout;
  const layers=w.ids.map((_,i)=>{
    const map=panelQuery(q,i);
    if(map.analysis || windList(map).some(w=>w.frame==="storm") || (i===0 && (q.comparison || q.ensemble)))
      throw Error("Use Save Explore for analyses, comparisons or storm winds, or omit scientific settings.");
    return groupOf("Map "+(i+1),map,run);
  });
  if(q.scene && q.arrows==="storm") throw Error("Use Save Explore for storm winds or omit scientific settings.");
  const scene=q.scene?{surfaces:surfaces(q),floor:q.floor,volume:q.volume,ztop:q.ztop,exag:q.exag,floorZ:q.floorZ,sigma:q.sigma,res:q.res,arrows:q.arrows,arrowRef:q.arrowRef}:undefined;
  return {...layout,layers,scene};
}

export function applyLayout(file:ReturnType<typeof reusableLayout>,current:MapQuery,run:Run) {
  const {maps,layout}=file;
  if(file.atmo3d_layout!==1 || !Number.isInteger(maps) || maps<1 || maps>MAX_PANELS || !validLayout(layout,maps))
    throw Error("Invalid Explore layout.");
  if(current.comparison?.triptych) throw Error("Leave the three-map comparison before applying a layout.");
  const w=loadLayout(workspace(maps),layout);
  const scene=w.tiles.some(t=>t.kind==="scene");
  if(scene && (!hasVolumes(run) || !run.fields.some(f=>f.ndim===3))) throw Error("This layout needs 3D fields.");
  let q:MapQuery={...current,scene:scene||undefined,sceneBox:scene?current.sceneBox:undefined};
  if(scene && !q.surfaces) q={...q,...sceneDefaults(run)};
  for(let n=panels(q).length+1;n>maps;n--) q=closePanel(q,n-1);
  for(let n=panels(q).length+1;n<maps;n++) q=splitPanel(q,n-1);
  if("layers" in file) {
    if(current.comparison || current.ensemble) throw Error("End the comparison or ensemble before loading saved layers.");
    if(!Array.isArray(file.layers) || file.layers.length!==maps) throw Error("Invalid layout layers.");
    file.layers.forEach((group:LayerGroup,i)=>{
      const next=applyGroup(group,panelQuery(q,i),run);
      if(Array.isArray(next)) throw Error("Map "+(i+1)+" needs "+next.join(", "));
      q=updatePanel(q,i,next);
    });
    if(scene) {
      const {surfaces,floor,volume,ztop,exag,floorZ,sigma,res,arrows,arrowRef}=file.scene??{};
      if(!surfaces) throw Error("Missing layout surfaces.");
      q={...q,surfaces,floor,volume,ztop,exag,floorZ,sigma,res,arrows,arrowRef};
    }
    // Validate imported layers with the same checks as Explore, without run-specific selections.
    const [second,...extra]=panels(q).map(({field,k,cmap,bounds,layers})=>({field,k,cmap,bounds,layers}));
    const check={...q,second,extra:extra.length?extra:undefined,scene:undefined,sceneBox:undefined,
      parcels:undefined,line:undefined,cuts:undefined,relative:undefined,section:undefined,sectionStyle:undefined,stream:undefined,primaryStorm:undefined};
    restore(JSON.stringify(settings(run,check,{x0:0,x1:1,y0:0,y1:1})),run,q.maxpix);
  }
  return {q,w};
}
