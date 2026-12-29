import type {MapData} from "../shared/api";
import type {Paths} from "../shared/parcelData";
import type {Line} from "./Tracking";

export type Cut={line:Line;data:MapData};
export type Probe={x:number;y:number;z?:number};
export const ends=(i:number)=>"ABCDEFGH".slice(2*i,2*i+2);

export function projection([a,b,c,d]:Line,x:number,y:number) {
  const dx=c-a,dy=d-b;
  return ((x-a)*dx+(y-b)*dy)/(dx*dx+dy*dy);
}

// Each pair in lines is one connected trajectory segment in grid km.
// Include arrivals but not departures so a sample on the plane counts once.
export function crossings(line:Line,paths:Paths,mark:(u:number,z:number,band:number)=>void) {
  const [a,b,c,d]=line, dx=c-a,dy=d-b;
  const {lines:p,trails}=paths;
  for(let i=0;i<p.length;i+=6) {
    const s=dx*(p[i+1]-b)-dy*(p[i]-a), e=dx*(p[i+4]-b)-dy*(p[i+3]-a);
    if(!((s<0 && e>=0)||(s>0 && e<=0))) continue;
    const t=s/(s-e);
    const u=projection(line,p[i]+t*(p[i+3]-p[i]),p[i+1]+t*(p[i+4]-p[i+1]));
    const z=p[i+2]+t*(p[i+5]-p[i+2]);
    if(u>=0 && u<=1 && Number.isFinite(z)) mark(u,z,trails[i/6]);
  }
}
