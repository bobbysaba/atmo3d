import { useEffect, useState, type Dispatch, type RefObject, type SetStateAction } from "react";
import { checkSource, subscribe, type MapQuery, type RunInfo } from "../shared/api";
import { params, session } from "./exploreStart";
import type { HoverStore } from "./hover";
import { carryToDataset, refreshedQuery } from "./refresh";
import type { useTracking } from "./Tracking";
import { panels } from "./workspace";

/** The open source as it changes: what the service says of it (new outputs, how far a job is), reading
 * it again, and opening another. */
export function useLiveSource({
  run, q, shown, setQ, setRun, replace, nt, every, rev, onSurface, setStage, refreshing, setRefreshing, browse, follow, playing, end,
  storm, setNotice, setHover, stopPan }: {
  run: RunInfo; q: MapQuery; shown: MapQuery | null; setQ: Dispatch<SetStateAction<MapQuery>>; setRun: (run: RunInfo) => void;
  replace: (run: RunInfo) => void; nt: number; every: number; // (every: seconds between checks, to begin with)
  rev: RefObject<number>; onSurface: RefObject<(() => void) | undefined>; setStage: (text: string) => void;
  refreshing: boolean; setRefreshing: (on: boolean) => void; browse: boolean; follow: boolean; playing: boolean; end: string;
  storm: ReturnType<typeof useTracking>; setNotice: (text: string) => void; setHover: HoverStore["set"]; stopPan: () => void;
}) {
  const [interval, setIntervalSeconds] = useState(every);
  const [offline, setOffline] = useState(false);
  const [checked, setChecked] = useState("");
  const [available, setAvailable] = useState(false);

  useEffect(() => {
    const url = new URL("api/events/" + session, location.href);
    url.searchParams.set("interval", String(interval));
    url.searchParams.set("source_id", run.source);
    url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
    return subscribe(url, ({ data }) => {
      const event = JSON.parse(data);
      if (event.idle) setNotice(event.detail); // (a public demo closed this idle page)
      if (event.source === run.source) {
        setChecked(new Date().toLocaleTimeString());
        setAvailable(event.outputs > event.available);
      }
      setOffline(false);
      if (event.rev === rev.current) {
        setStage(event.stage);
        if (event.stage === "surface") {
          onSurface.current?.();
          onSurface.current = undefined;
        }
      }
    }, () => {setStage("");setOffline(true);}, () => setOffline(false));
  }, [interval, run.source]);
  useEffect(() => {
    if (!browse && available && !refreshing && !document.hidden && shown === q &&
        (follow || (playing && end === "wait" && q.t === nt - 1))) void refresh();
  }, [browse, available, refreshing, shown, q, follow, playing, end, nt]);

  async function refresh() {
    setAvailable(false);
    setRefreshing(true);
    try {
      const response = await fetch("api/refresh?source_id=" + run.source, { method: "POST" });
      const next = await response.json();
      if (!response.ok) throw new Error(next.detail ?? response.statusText);
      checkSource(next);
      stopPan();
      const moved=panels(q).some(p=>p.hold!==undefined && !next.times.includes(run.times[p.hold]));
      setNotice(moved?"A frozen output disappeared during refresh. The affected maps now show the nearest available time.":"");
      setHover(null);
      setChecked(new Date().toLocaleTimeString());
      storm.load();
      setRun(next);
      setQ(p => refreshedQuery(p, run, next, follow && !playing));
    } catch (e) {
      setNotice(String(e));
    } finally {
      setRefreshing(false);
    }
  }

  // follow: go to its new outputs as they come; keepTime: another form of this run opens at its time.
  async function openDataset(folder: string, fresh: boolean, follow = false, keepTime = false) {
    const query = new URLSearchParams({ source_id: run.source, folder });
    const response = await fetch("api/refresh?" + query, { method: "POST" });
    const next = await response.json();
    if (!response.ok) throw new Error(next.detail ?? response.statusText);
    checkSource(next);
    carryToDataset(params, q, run, next, fresh);
    if (follow) params.set("follow", "1");
    else if (keepTime && next.times.includes(run.times[q.t])) params.set("t", String(next.times.indexOf(run.times[q.t])));
    history.replaceState(null, "", "?" + params); // (a browser reload keeps them too)
    replace(next);
  }
  return {offline,interval,setIntervalSeconds,checked,available,refresh,openDataset};
}
