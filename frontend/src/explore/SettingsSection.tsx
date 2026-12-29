// The inspector's Settings section: live-output checks, browser preferences and the
// opt-in performance view.
import type { ReactNode } from "react";
import { DEMO_WHY, isDemo } from "../shared/api";
import { AppSettings } from "./AppSettings";
import { SPEEDS } from "./latest";
import { FRAME_MIB, type Prefs } from "./Preferences";

export function SettingsSection({prefs,keep,interval,checked,setInterval,setSpeed,setEnd,setGrid,place,layout,performance}:{
  prefs:Prefs; keep:(change:Partial<Prefs>)=>void; interval:number; checked:string;
  setInterval:(seconds:number)=>void; setSpeed:(ms:number)=>void; setEnd:(end:string)=>void;
  setGrid:(on:boolean)=>void; place:(pinned:boolean,side:Prefs["side"])=>void;
  layout:{canSave:boolean;save:()=>void}; performance:ReactNode;
}) {
  return <div className="settings-section">
    <strong>Live outputs</strong>
    <label>Check every (s)
      <input type="number" min={5} value={interval} onChange={e => setInterval(Math.max(5, Math.trunc(Number(e.target.value))||60))} /></label>
    <span>{checked ? "Checked " + checked : "Awaiting first check"}</span>
    <details className="layer-card preferences"><summary>Preferences</summary><div className="layer stack">
      <small>Saved in this browser as you change them. atmo3d settings below set map pixels, cache size and readers.</small>
      <label>Playback speed<select value={prefs.speed} onChange={e=>setSpeed(Number(e.target.value))}>
        {SPEEDS.map(([ms,label])=><option key={ms} value={ms}>{label}</option>)}</select></label>
      <label>At last output<select value={prefs.end} onChange={e=>setEnd(e.target.value)}>
        <option value="stop">Stop at end</option><option value="loop">Loop</option><option value="wait">Wait for new outputs</option></select></label>
      <label><input type="checkbox" checked={prefs.grid} onChange={e=>setGrid(e.target.checked)}/>Coordinate grid on new pages</label>
      <label>Inspector<select value={(prefs.pinned?"pin-":"")+prefs.side} onChange={e=>{
        const [pinned,side]=e.target.value.startsWith("pin-")?[true,e.target.value.slice(4)]:[false,e.target.value];
        place(pinned,side as Prefs["side"]);
      }}><option value="right">Floating right</option><option value="left">Floating left</option>
        <option value="pin-right">Pinned right</option><option value="pin-left">Pinned left</option></select></label>
      <div><button disabled={!layout.canSave} title="Use this arrangement when a page opens with the same number of maps"
        onClick={layout.save}>Save layout as default</button>
      <button disabled={!prefs.layout} onClick={()=>keep({layout:undefined})}>Clear default layout</button></div>
      <small>Layout changes stay with this page until saved as the default. Save Explore keeps a whole investigation.</small>
      <label>Browser frame cache<select value={prefs.frameMiB} onChange={e=>keep({frameMiB:Number(e.target.value)})}>
        {FRAME_MIB.map(n=><option key={n} value={n}>{n?n+" MiB":"Off"}</option>)}</select></label>
      <label><input type="checkbox" checked={prefs.preview} onChange={e=>keep({preview:e.target.checked})}/>Preview single maps at 640 px during Fastest playback</label>
      <small>Small features may disappear. Pause to restore the configured resolution.</small>
      <label><input type="checkbox" checked={prefs.sharpen} onChange={e=>keep({sharpen:e.target.checked})}/>Sharpen maps to the screen when idle</label>
      <small>Half a second after a map draws, thinned cells load again at screen resolution. Turn off on a slow connection.</small>
      <label><input type="checkbox" checked={prefs.holdRange} onChange={e=>keep({holdRange:e.target.checked})}/>Hold automatic colour ranges during playback</label>
      <label><input type="checkbox" checked={prefs.performance} onChange={e=>keep({performance:e.target.checked})}/>Show performance</label>
    </div></details>
    {isDemo() ? <small>atmo3d settings: {DEMO_WHY}</small> : <AppSettings />}
    {performance}
  </div>;
}
