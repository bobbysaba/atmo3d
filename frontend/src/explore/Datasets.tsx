import { PackageTool, type SourceInfo } from "./PackageTool";
import "./datasets.css";
import { useEffect, useRef, useState } from "react";
import { isDemo, type Ensemble, type RunInfo } from "../shared/api";

export async function read(url: string, signal: AbortSignal) {
  const response = await fetch(url, { signal, cache: "no-store" });
  const result = await response.json();
  if (!response.ok) throw new Error(result.detail ?? response.statusText);
  return result;
}

type Settings = { raw: string; diff?: string; overview: Record<string, number | string> };

export function filterPaths(paths:string[], favorites:string[], query:string, only:boolean, metadata:Record<string,string>={}) {
  const stars = new Set(favorites);
  const terms = query.toLowerCase().trim().split(/\s+/);
  return paths.filter(p => {
    const text=(p+" "+(metadata[p]??"")).toLowerCase();
    return (!only || stars.has(p)) && terms.every(term=>text.includes(term));
  })
    .sort((a,b) => Number(stars.has(b)) - Number(stars.has(a)));
}

/** Whether the search text is a path, whose folder can be looked in, not words to filter by. */
export const isPath = (text:string) => /^(\/|~(\/|$)|[A-Za-z]:[\\/])/.test(text.trim());

export function sourceLines(text:string, query:string) {
  const needle = query.toLowerCase();
  return text.replace(/\n$/, "").split("\n").map((line,i) => ({line,number:i+1}))
    .filter(row => row.line.toLowerCase().includes(needle));
}

function recentPaths():string[] {
  try {
    const paths=JSON.parse(localStorage.getItem("atmo3d.recent")??"[]");
    return Array.isArray(paths)?paths.filter(p=>typeof p==="string"):[];
  } catch {return [];}
}

export function rememberDataset(path:string) {
  try {
    localStorage.setItem("atmo3d.recent",JSON.stringify([path,...recentPaths().filter(p=>p!==path)].slice(0,20)));
  } catch { /* Browsing still works without persistent storage. */ }
}

function folder(path:string) {
  return path.split("/").filter(Boolean).at(-1) || path;
}

export function panelTimesUrl(source_id:string,folder:string) {
  return "api/panel-times?"+new URLSearchParams({source_id,folder});
}

type Found = {paths:string[];types:Record<string,string>};
export type Catalog = {paths:string[];types?:Record<string,string>;complete:boolean;metadata?:Record<string,string>;sources?:SourceInfo[]};

export function catalogPaths(previous:string[], result:Catalog) {
  return result.complete ? result.paths : [...new Set([...result.paths,...previous])];
}

export function useRead<T>(url?:string) {
  const [loaded,setLoaded] = useState<string>();
  const [data,setData] = useState<T>();
  const [error,setError] = useState("");
  const [attempt,retry] = useState(0);
  useEffect(() => {
    setLoaded(url);
    setError(""); setData(undefined);
    if (!url) return;
    const ctl = new AbortController();
    read(url,ctl.signal).then(result => { if (!ctl.signal.aborted) setData(result); })
      .catch(e => { if (!ctl.signal.aborted) setError(String(e)); });
    return () => ctl.abort();
  },[url,attempt]);
  return {data:loaded===url?data:undefined,error:loaded===url?error:"",retry:()=>retry(n=>n+1)};
}

function metadata(info:RunInfo, settings?:Settings|null):Record<string,string|number> {
  return {
    Model:info.model || "—", Outputs:info.times.length,
    Coverage:info.time_labels.length ? info.time_labels[0]+" – "+info.time_labels.at(-1) : "—",
    Grid:info.ni && info.nj ? [info.ni,info.nj,info.nk].join(" × ") : "—",
    "X range (km)":info.extent.slice(0,2).map(n=>+n.toFixed(3)).join(" – "),
    "Y range (km)":info.extent.slice(2).map(n=>+n.toFixed(3)).join(" – "),
    Variables:info.fields.length, ...settings?.overview,
  };
}

function Source({text,diff}:{text:string;diff:boolean}) {
  const [query,search] = useState("");
  const lines = sourceLines(text,query);
  return <>
    <input type="search" aria-label={diff?"Search differences":"Search namelist"} placeholder="Find lines"
      value={query} onChange={e=>search(e.target.value)}/>
    {lines.length ? <pre tabIndex={0}>{lines.map(({line,number})=>
      <span key={number}>{!diff && <i>{number}</i>}{line}{"\n"}</span>)}</pre> : <p>No matching lines.</p>}
  </>;
}

function Variables({fields}:{fields:RunInfo["fields"]}) {
  const [query,search] = useState("");
  const matches = fields.filter(f=>[f.name,f.label,f.group,f.units].join(" ").toLowerCase().includes(query.trim().toLowerCase()));
  return <>
    <input type="search" aria-label="Search variables" placeholder="Name, label, group or units"
      value={query} onChange={e=>search(e.target.value)}/>
    <p role="status">{matches.length} of {fields.length} variables</p>
    {matches.map(f=><div className="ds-field" key={f.name}>
      <strong>{f.name} · {f.ndim}D{f.derived && " · Derived"}</strong><span>{f.label}</span><span>{f.units}</span><span>{f.group}</span>
    </div>)}
  </>;
}

function settingsUrl(run:RunInfo|null,path:string) {
  return "api/settings?"+new URLSearchParams({folder:path,source_id:run?.source ?? ""});
}

function Inspector({run,info,current,tab}:{run:RunInfo|null;info:RunInfo;current:ReturnType<typeof useRead<Settings|null>>;tab:string}) {
  const own = run?.path===info.path;
  const selected = useRead<Settings|null>(own ? undefined : settingsUrl(run,info.path));
  const {data,error,retry} = own ? current : selected;
  const overview = metadata(info,data);
  const original = run ? metadata(run,current.data) : {};
  const comparing = tab==="Compare" && !!run && !own;
  if (tab==="Variables") return <Variables fields={info.fields}/>;
  if (tab==="Compare" && !comparing) return <p>Select another folder to inspect differences. Your map stays unchanged.</p>;
  return <>
    {tab!=="Namelist" && <table>
      {comparing && run && <thead><tr><th>Property</th><th title={run.path}>Open · {folder(run.path)}</th>
        <th title={info.path}>Selected · {folder(info.path)}</th></tr></thead>}
      <tbody>{[...new Set([...Object.keys(overview),...(comparing?Object.keys(original):[])])].map(key=>
        <tr key={key}><th scope="row">{key}</th>{comparing && <td>{original[key]??"—"}</td>}<td>{overview[key]??"—"}</td></tr>)}</tbody>
    </table>}
    {comparing && current.error && <p role="alert">Open run · {current.error} <button onClick={current.retry}>Retry</button></p>}
    {comparing && <h3>Raw differences · open → selected</h3>}
    {error ? <p role="alert">Settings · {error} <button onClick={retry}>Retry settings</button></p> :
      data===undefined ? <p role="status">Reading settings…</p> :
      comparing ? data?.diff===undefined ? <p>Raw differences unavailable.</p> :
        data.diff==="" ? <p>No namelist differences.</p> : <Source key="diff" text={data.diff} diff/> :
      tab==="Namelist" && (data?.raw ? <Source key="raw" text={data.raw} diff={false}/> : <p>No namelist available.</p>)}
  </>;
}

export function Datasets({ run, close, open, compare, ensemble, start }: {
  ensemble?: Ensemble; start: (selection: Ensemble) => void;
  compare: (reference: RunInfo) => void;
  /** null: the welcome browser of a service started without a dataset. */
  run: RunInfo | null; close: () => void; open: (path: string, fresh: boolean, follow?: boolean) => Promise<void>;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const welcome = !run;
  const [listed,setPaths] = useState(run ? [run.path] : []);
  const [found,setFound] = useState<Found>(); // (what the typed folders hold, until a rescan lists it too)
  const [finding,setFinding] = useState(false);
  const [notice,setNotice] = useState("");
  const paths = [...new Set([...listed,...found?.paths??[]])];
  const [path,select] = useState(run?.path ?? "");
  const [filter,search] = useState("");
  const [only,starsOnly] = useState(false);
  const [source,getFrom] = useState<SourceInfo>(); // (a "Get data" panel, in the list's place)
  const [tab,show] = useState("Overview");
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  const catalog = useRead<Catalog>("api/datasets");
  const [lastScan,remember] = useState<Catalog>();
  const known = new Set([...(catalog.data ?? lastScan)?.paths??[],...found?.paths??[]]);
  const scanning = !catalog.data && !catalog.error;
  const available = known.has(path);
  const article = useRef<HTMLElement>(null);
  const current = useRead<Settings|null>(run ? settingsUrl(run,run.path) : undefined);
  const details = useRead<RunInfo>(path===run?.path || !known.has(path) ? undefined : "api/details?folder="+encodeURIComponent(path));
  const info = run && path===run.path ? run : details.data?.path===path ? details.data : undefined;
  useEffect(()=>{
    const modal=dialog.current!;
    modal.showModal();
    modal.querySelector("input")?.focus();
    return ()=>modal.close();
  },[]);
  useEffect(()=>{
    const result=catalog.data;
    if (!result) return;
    remember(result);
    setPaths(previous=>catalogPaths(previous,result));
    if (result.complete) select(p=>result.paths.includes(p)?p:run?.path ?? result.paths[0] ?? "");
    else if (!run) select(p=>p || result.paths[0] || "");
  },[catalog.data,run?.path]);
  const [favorites, setFavorites] = useState<string[]>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem("atmo3d.favorites") ?? "[]");
      return Array.isArray(saved) ? saved : [];
    } catch { return []; }
  });
  function favorite() {
    const next = favorites.includes(path) ? favorites.filter(p => p !== path) : [...favorites, path];
    setFavorites(next);
    try { localStorage.setItem("atmo3d.favorites", JSON.stringify(next)); }
    catch { setError("Favorites are available only for this visit."); }
  }
  const pending=useRef<AbortController|null>(null);
  useEffect(()=>()=>pending.current?.abort(),[run?.source]);
  const [members, setMembers] = useState(ensemble?.folders ?? []);
  async function reference(group=false) {
    if (!run) return;
    setError(""); setBusy(true);
    const ctrl=new AbortController();
    pending.current=ctrl;
    try {
      const query = new URLSearchParams({source_id:run.source, folder:path});
      const response = group ? await fetch("api/ensemble?source_id="+encodeURIComponent(run.source), {
        method:"POST",signal:ctrl.signal,headers:{"Content-Type":"application/json"},body:JSON.stringify(members)
      }) : await fetch("api/reference?" + query, {method:"POST",signal:ctrl.signal});
      const result = await response.json();
      if(ctrl.signal.aborted) return;
      if (!response.ok) throw new Error(result.detail ?? response.statusText);
      if (group) start({id:result.id,labels:result.labels,folders:members,stat:"mean",minimum:1,threshold:0,above:true,percentile:90});
      else compare(result);
      leave();
    } catch (e) {
      if(ctrl.signal.aborted) return;
      setError(String(e));
      setBusy(false);
    }
  }
  function replace(fresh: boolean, target=path) {
    setError(""); setBusy(true);
    open(target, fresh).catch(e => { setError(String(e)); setBusy(false); });
  }
  function leave() {
    dialog.current?.close();
    close();
  }
  const metadataIndex=(catalog.data??lastScan)?.metadata;
  const sources=(catalog.data??lastScan)?.sources??[];
  const types:Record<string,string>={...(catalog.data??lastScan)?.types,...found?.types};
  const [recent]=useState(recentPaths);
  const [recentOnly,setRecentOnly]=useState(false);
  const [sort,setSort]=useState<"Folder"|"Type"|"Directory">("Folder");
  const [descending,reverse]=useState(false);
  const [kind,setKind]=useState("");
  const [directory,setDirectory]=useState("");
  const [tips,setTips]=useState(false);
  const parent=(p:string)=>p.slice(0,p.lastIndexOf("/")) || "/";
  const dirs=[...new Set(paths.map(parent))];
  const column=(p:string)=>sort==="Folder"?folder(p):sort==="Type"?types[p]??"":parent(p);
  const results=filterPaths(recentOnly?recent.filter(p=>paths.includes(p)):paths,favorites,filter,only,metadataIndex)
    .filter(p=>(!directory || parent(p)===directory) && (!kind || types[p]===kind));
  if(!recentOnly) results.sort((a,b)=>(descending?-1:1)*column(a).localeCompare(column(b),undefined,{numeric:true}));
  const clear=()=>{setRecentOnly(false);search("");starsOnly(false);setDirectory("");setKind("");};
  const favoriteSelected=favorites.includes(path);
  const member=members.includes(path);

  const eligible=!!(run?.z && info?.z);
  const comparable=!!run && !!info && info.model===run.model && !run.z===!info.z; // (the service checks the place)
  const typed=filter.trim();
  const direct=!isDemo() && isPath(typed) && !known.has(typed);
  async function find() {  // (on request only: a search per keystroke would list many folders)
    setError(""); setNotice(""); setFinding(true);
    const ctrl=new AbortController();
    pending.current=ctrl;
    try {
      const response=await fetch("api/find?folder="+encodeURIComponent(typed),{method:"POST",signal:ctrl.signal});
      const result:Found & {folder:string;complete:boolean;detail?:string}=await response.json();
      if(ctrl.signal.aborted) return;
      if(!response.ok) throw new Error(result.detail ?? response.statusText);
      setFound(old=>({paths:[...new Set([...old?.paths??[],...result.paths])],types:{...old?.types,...result.types}}));
      clear(); search(result.folder);
      setNotice((result.paths.length?"":"No runs found in that folder. ")+
        (result.complete?"":"The search stopped before the end: type a folder nearer the runs to see more."));
      if(welcome && result.paths.length===1 && result.paths[0]===result.folder) replace(true,result.folder);
      else if(result.paths.length) select(result.paths[0]);
    } catch(e) {
      if(!ctrl.signal.aborted) setError(e instanceof Error?e.message:String(e));
    } finally {
      if(!ctrl.signal.aborted) setFinding(false);
    }
  }
  return <dialog className="datasets" ref={dialog} aria-label={welcome?"Open a dataset":"Datasets"}
    onCancel={e=>{e.preventDefault();if(!busy && !welcome) leave();}}>
    <header>
      <strong><img src={new URL("./atmo3d-helix-navy-128.svg",import.meta.url).href} alt=""/>atmo<b>3d</b></strong>
      <span>{welcome?"Open dataset":"Switch dataset"}</span>
      <button aria-expanded={tips} onClick={()=>setTips(!tips)}>Search tips</button>
      {!welcome && <button disabled={busy} onClick={leave}>Return to Explore</button>}
    </header>
    {tips && <div className="ds-row">Combine words to search paths and metadata for open runs.
      {!isDemo() && " Type a folder's full path and press Enter to list the runs in it."}</div>}
    <div className="catalog">
      <aside aria-label="Dataset library">
        <small>Library</small>
        <button aria-pressed={!only&&!directory&&!recentOnly} onClick={clear}>All datasets <span>{paths.length}</span></button>
        <button aria-pressed={recentOnly} onClick={()=>{setRecentOnly(!recentOnly);starsOnly(false);setDirectory("");}}>Recent</button>
        <button aria-pressed={only} onClick={()=>{setRecentOnly(false);starsOnly(!only);setDirectory("");}}>★ Favorites</button>
        {dirs.length>0 && <small>Data directories</small>}
        {dirs.map(d=><button key={d} title={d} aria-pressed={directory===d}
          onClick={()=>{setRecentOnly(false);setDirectory(directory===d?"":d);starsOnly(false);}}>{folder(d)}</button>)}
        {!!sources.length && <small>Get data</small>}
        {sources.map(s=><button key={s.key} title={s.tip} aria-pressed={source?.key===s.key}
          onClick={()=>getFrom(source?.key===s.key?undefined:s)}>{s.label}</button>)}
      </aside>
      {source && <div className="ds-list"><div className="ds-row"><h2>{source.label}</h2>
        <button onClick={()=>getFrom(undefined)}>Back to datasets</button></div>
        <PackageTool key={source.key} tool={source} open={(p,follow)=>open(p,true,follow)}/></div>}
      <div className="ds-list" hidden={!!source}>
        <div className="ds-row ds-search">
      <input type="search" aria-label={metadataIndex?"Search paths and open run metadata":"Search paths"} placeholder="Search folders, metadata or paste a path"
        value={filter} onChange={e=>{search(e.target.value);setNotice("");}} onKeyDown={e=>{
          if(e.key!=="Enter" || busy || finding || e.nativeEvent.isComposing) return;
          const match=results.find(p=>p===filter.trim())??(results.length===1?results[0]:undefined);
          if(direct) void find();
          else if(match && known.has(match)) {select(match);setError("");}
        }}/>
          <select aria-label="Dataset type" value={kind} onChange={e=>setKind(e.target.value)}>
            <option value="">All types</option>
            {[...new Set(Object.values(types).filter(Boolean))].sort().map(k=><option value={k} key={k}>{k}</option>)}
          </select>
          {(filter||kind||directory||only||recentOnly) && <button onClick={clear}>Clear</button>}
          {direct && <button disabled={busy || finding} onClick={()=>void find()}>{finding?"Searching…":"Search this folder"}</button>}
        </div>
        <div className="ds-row" role="status">
          <h2>{recentOnly?"Recent":only?"Favorites":directory?folder(directory):"All datasets"}</h2> {results.length} of {paths.length} folders
          {catalog.error ? <span role="alert">{catalog.error}</span> :
            !catalog.data ? " · Scanning configured roots…" : !catalog.data.complete && " · Partial scan"}
          {finding?" · Searching "+typed+"…":notice && " · "+notice}
          {(catalog.data || catalog.error) && <button disabled={busy} onClick={()=>{setFound(undefined);catalog.retry();}}>Rescan</button>}
        </div>
        <div className="ds-columns">{(["Folder","Type","Directory"] as const).map(c=>
          <button key={c} disabled={recentOnly} onClick={()=>{reverse(sort===c && !descending);setSort(c);}}>
            {c}{!recentOnly && sort===c && (descending?" ↓":" ↑")}</button>)}</div>
        <nav aria-label="Dataset folders">
          {!results.length && <p>{only?"No matching favorites. Select a folder and choose Favorite.":
            direct?"Press Enter to look for runs in this folder.":
            welcome && catalog.data?.paths.length===0?"No runs found under runs_root. Set it in the settings file, or type a folder's full path above and press Enter.":
            "No matching folders."}</p>}
          {results.map(p=><button title={p} key={p} disabled={busy || (!!lastScan && !known.has(p))} aria-pressed={path===p} onClick={()=>{
            select(p);setError("");
          }}>
            <span><strong>{favorites.includes(p) && "★ "}{folder(p)}</strong>
            {p===run?.path && <em>Open</em>}{members.includes(p) && <em>Ensemble</em>}
            {lastScan && !known.has(p) && <em>Unavailable · rescan</em>}
            </span><span>{types[p]||"—"}</span><span>{parent(p)}</span>
          </button>)}
        </nav>
      </div>
      <section aria-label="Selected dataset">
        <div className="ds-row">
          <h2>{path?folder(path):"No folder selected"}</h2><em>{path===run?.path?"Open run":"Selected"}</em>
          {path && !results.includes(path) && <button onClick={clear}>Clear filters to see selection</button>}
          <button disabled={!path} aria-pressed={favoriteSelected} onClick={favorite}>{favoriteSelected?"★ Remove favorite":"☆ Favorite"}</button>
        </div>
        <div className="ds-path" title={path}>{path}</div>
        <div className="ds-row" role="group" aria-label="Dataset information">
          {["Overview","Variables","Namelist",...welcome?[]:["Compare"]].map(name=>
            <button key={name} aria-pressed={tab===name} onClick={()=>{show(name);article.current?.scrollTo(0,0);}}>{name}</button>)}
        </div>
        <article ref={article} key={path} tabIndex={0} aria-label={tab}>
          {!path ? <p>{scanning?"Scanning configured roots…":"Select a folder."}</p> :
            lastScan && !known.has(path) ? <p>Folder unavailable. Rescan to try again.</p> :
            details.error ? <p role="alert">{details.error} <button onClick={details.retry}>Retry details</button></p> :
            info ? <Inspector run={run} info={info} current={current} tab={tab}/> :
            <p role="status">Reading dataset…</p>}
        </article>
        {run && members.length>0 && <details className="ds-members">
          <summary>Review ensemble · open run + {members.length}</summary>
          <div>Open · {run.path}</div>
          {members.map(p=><div key={p}>{p} {!known.has(p) && " · Unavailable "}<button disabled={busy} aria-label={"Remove "+p}
            onClick={()=>setMembers(members.filter(m=>m!==p))}>Remove</button></div>)}
          <button disabled={busy || scanning || !run.z || members.some(p=>!known.has(p))}
            onClick={()=>reference(true)}>Map ensemble mean</button>
        </details>}
        {error && <div role="alert">{error}</div>}
        {busy && <div role="status">Opening…</div>}
        {!welcome && <footer>
          {comparable && <div className="ds-row">
            {eligible && path!==run?.path && <button disabled={busy || !available} aria-pressed={member}
              onClick={()=>setMembers(member?members.filter(p=>p!==path):[...members,path])}>
              {member?"Remove from ensemble":"Add to ensemble"}</button>}
            <button disabled={busy || !available} onClick={()=>reference()}>Compare map fill</button>
            <small>{path===run?.path?"Compare with the previous output when available.":
              eligible?"Keep the open run and compare fills. A run on another grid is interpolated onto this one.":
              "Keep the open run and compare fills. Both must be from the same radar site."}</small>
          </div>}
          <div className="ds-row">
            <button className="ds-primary" disabled={busy || !info || !available} onClick={()=>replace(false)}>Replace</button>
            <button disabled={busy || !info || !available} onClick={()=>replace(true)}>Start fresh</button>
            <small>Both open the first output with echo. Replace keeps compatible fill, contour and level settings. Start fresh uses defaults.</small>
          </div>
        </footer>}
      </section>
    </div>
    {welcome && <footer className="ds-row"><span>{path||"Select a dataset"}</span>
      <button className="ds-primary" disabled={busy || !info || !available || !results.includes(path)} onClick={()=>replace(true)}>Open dataset →</button>
    </footer>}
  </dialog>;
}
