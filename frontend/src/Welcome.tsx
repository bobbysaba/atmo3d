import { useEffect, useState } from "react";
import App from "./explore/App";
import { Datasets } from "./explore/Datasets";
import { params } from "./explore/exploreStart";
import { tabSource } from "./shared/api";

/** Checks whether the service has a dataset open. A service started without one (no run
 * given and no default_run) answers 409 with welcome: the dataset browser opens first. */
export async function bootState(response: Response): Promise<"open" | "welcome"> {
  if (response.ok) return "open";
  const body = await response.json().catch(() => ({}));
  if (response.status === 409 && body.welcome) return "welcome";
  throw new Error(body.detail ?? response.statusText);
}

export async function openFirst(path: string) {
  const response = await fetch("api/open?" + new URLSearchParams({ folder: path }), { method: "POST" });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail ?? response.statusText);
}

export default function Welcome() {
  const [state, setState] = useState<"loading" | "open" | "welcome">("loading");
  const [error, setError] = useState("");
  useEffect(() => {
    fetch("api/run?source_id=" + tabSource(), { cache: "no-store" }).then(bootState).then(setState).catch(e => setError(String(e)));
  }, []);
  if (error) return <div className="error">{error}</div>;
  if (state === "open") return <App />;
  if (state === "loading") return <div className="badge">Connecting…</div>;
  return <Datasets run={null} close={() => {}} compare={() => {}} start={() => {}}
    open={async (path, _, follow) => { await openFirst(path); if (follow) params.set("follow", "1"); setState("open"); }} />;
}
