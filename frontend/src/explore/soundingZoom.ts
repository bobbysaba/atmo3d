export type Axis = "skew" | "hodo";
export type Axes = Record<Axis,{frame:number[]; transform:number[][]}>;
export type Limits = Partial<Record<Axis,number[]>>;

export function plotAt(axes:Axes,[x,y]:number[]) {
  return (["skew","hodo"] as const).find(key=>{
    const [l,t,r,b]=axes[key].frame;
    return x>=l && x<=r && y>=t && y<=b;
  });
}

// Convert a window in the original image to bottom-edge temperature and log pressure
// or to wind components. Shift at the service boundaries without stretching a pan.
function windowLimits(axes:Axes,key:Axis,x0:number,y0:number,x1:number,y1:number):Limits|undefined {
  const [u,v]=axes[key].transform;
  const skew=key==="skew";
  const a=u[0]*x0+u[1]*y1+u[2], b=u[0]*x1+u[1]*y1+u[2];
  const c=v[0]*x0+v[1]*y1+v[2], d=v[0]*x0+v[1]*y0+v[2];
  const dx=Math.max(0,-1000-a)+Math.min(0,1000-b);
  const dy=skew?Math.max(0,-d)+Math.min(0,Math.log10(1200)-c)
               :Math.max(0,-1000-c)+Math.min(0,1000-d);
  const bottom=skew?Math.min(1200,10**(c+dy)):c+dy, top=skew?10**(d+dy):d+dy;
  if(b-a<.01 || b-a>2000 || Math.abs(top-bottom)<.01 ||
     Math.abs(d-c)>(skew?Math.log10(1200):2000)) return;
  return {[key]:[a+dx,b+dx,bottom,top]};
}

export function zoomBox(axes:Axes,start:number[],end:number[]) {
  const key=plotAt(axes,start);
  if(!key) return;
  const [left,top,right,bottom]=axes[key].frame;
  const [x,y]=start;
  const x0=Math.max(left,Math.min(x,end[0])), x1=Math.min(right,Math.max(x,end[0]));
  const y0=Math.max(top,Math.min(y,end[1])), y1=Math.min(bottom,Math.max(y,end[1]));
  if(x1-x0<.01 || y1-y0<.01) return;
  return windowLimits(axes,key,x0,y0,x1,y1);
}

export function movePlot(axes:Axes,key:Axis,[x,y]:number[],[toX,toY]:number[],factor=1) {
  const [l,t,r,b]=axes[key].frame;
  return windowLimits(axes,key,x+(l-toX)*factor,y+(t-toY)*factor,x+(r-toX)*factor,y+(b-toY)*factor);
}

// Keep the SVG isolated in an image. Paths, buoyancy fills and level labels switch together.
export function parcelImage(image:string, parcel:string) {
  const [header,encoded]=image.split(",");
  const css=["ml","sb","mu"].filter(p=>p!==parcel).map(p=>'[id^="parcel-'+p+'-"]').join(",");
  return header+","+btoa(atob(encoded).replace("</svg>",'<style>'+css+'{display:none}</style></svg>'));
}

// The 9-inch Matplotlib SVG uses points and a height of 56% of its width.
export function motionPosition([u,v]:number[][], motion:number[]|null) {
  if(!motion) return null;
  return [648*(motion[0]-u[2])/u[0],362.88*(motion[1]-v[2])/v[1]];
}
