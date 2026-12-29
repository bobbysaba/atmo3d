"""atmo3d bench: how long the browser app's requests take on this machine.

    atmo3d bench RUN [options]     time a fixed list of requests on RUN
    atmo3d bench --demo            the same on the demo run (checks it works)
    atmo3d bench --report FILE     summary of a timing log (atmo3d RUN --timing FILE)

The service is started as `atmo3d` does, on this machine only and behind a
key, and a fixed list of the page's requests is sent to it one at a time: the wall time
includes the answer's trip over HTTP, not the browser's drawing. Results the series cache
keeps on disk go to a folder of this run's own, so nothing measured was made before.

Run it where you run the app (a compute node with the run's data), not on a login node: it
reads several full 3D fields."""
import argparse
import json
import os
import struct
import tempfile
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlencode

from .. import config


def _head(body):
    """The JSON head of a map answer (pack())."""
    n, = struct.unpack_from("<I", body)
    return json.loads(body[4:4 + n])


class Client:
    def __init__(self, port, key):
        from .key import Locked
        self.root = f"http://127.0.0.1:{port}"
        self.headers = {"Cookie": f"{Locked(None, key).cookie}={key}",
                        "Sec-Fetch-Site": "same-origin", "Content-Type": "application/json"}
        # (straight to this machine, whatever proxy the environment names)
        self.open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open

    def __call__(self, path, body=None, method=None, **query):
        ask = urllib.request.Request(f"{self.root}{path}?{urlencode(query)}", headers=self.headers,
                                     data=None if body is None else json.dumps(body).encode(),
                                     method=method)
        try:
            with self.open(ask, timeout=1800) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{e.code} {e.read().decode(errors='replace')[:200]}") from None


def requests(info, t, steps, field=None, no_3d=False):
    """[(label, path, query, JSON body, cold)]: the requests played, for run `info` from
    output t.  cold: the 3D cache is emptied first."""
    names = {f["name"]: f for f in info["fields"]}
    fill = field or info["fill"]
    if fill not in names:
        raise SystemExit(f"atmo3d bench: no field {fill} in this run")
    source, contour, nt = info["source"], info["contour"], len(info["times"])
    z = info.get("z")
    k = min(range(len(z)), key=lambda i: abs(z[i] - 1)) if z else 0
    base = dict(source_id=source, fill=fill, fk=k, contour=contour, ck=k, t=t)
    x0, x1, y0, y1 = info["extent"]
    x, y, w, h = (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0
    out = [("map: first time (nothing cached)", "/api/map", base, None, True)]
    last = min(nt - 1, t + steps)
    out += [(f"map: step to a new time ({i})", "/api/map", dict(base, t=i), None, False)
            for i in range(t + 1, last + 1)]
    out += [("map: back to a time already read", "/api/map", base, None, False),
            ("map: next level", "/api/map", dict(base, fk=min(k + 1, info["nk"] - 1)), None, False)]
    if info["wind_frames"]:
        out.append(("map: with wind vectors", "/api/map",
                    dict(base, wind=info["wind_frames"][0], wk=k), None, False))
    if names[fill]["ndim"] == 3:
        out.append((f"map: column max of {fill}", "/api/map", dict(base, fk="max"), None, True))
    out.append(("map: zoom in 4x", "/api/map",
                dict(base, view=f"{x - w / 8},{x + w / 8},{y - h / 8},{y + h / 8}"), None, False))
    if info["capabilities"].get("soundings"):
        for label, dx, cold in (("first", 0, True), ("another point", w / 10, False)):
            out.append((f"sounding: {label}", "/api/soundings", {},
                        dict(source=source, points=[dict(t=t, x=x + dx, y=y)]), cold))
    if z and contour:
        line = dict(source_id=source, t=t, mode="section", section=contour,
                    line=f"{x0 + w / 4},{y},{x0 + 3 * w / 4},{y}")
        out += [("section: first", "/api/map", line, None, True),
                ("section: again", "/api/map", line, None, False)]
        if not no_3d:
            scene = dict(source_id=source, t=t, mode="scene", fill="", contour=contour)
            out += [("3D: first", "/api/map", scene, None, True),
                    ("3D: another threshold", "/api/map", dict(scene, iso=15), None, False)]
    if info["capabilities"].get("grid"):
        series = dict(source=source, field=fill, level=k, statistic="max", threshold=0, start=0,
                      box=[x - w / 8, x + w / 8, y - h / 8, y + h / 8])
        out += [("series: first outputs of a region", "/api/series", {}, series, True),
                ("series: again", "/api/series", {}, series, False)]
    return out


def play(path, args, say=print):
    """Start the service on `path`, send requests(), stop it: dict(info, rows)."""
    import uvicorn

    from . import create_app
    from .key import Locked, make
    from ..__main__ import _free_port
    from ..core import pool
    from ..core.run import MAX_READERS
    cache, workers = config.cache_gb()[0], config.workers()[0]
    pool.warm(min(workers, MAX_READERS))
    with tempfile.TemporaryDirectory(prefix="atmo3d-bench-") as kept:
        config.override("cache_dir", kept, "bench")
        t0 = time.perf_counter()
        app, key = create_app(path, cache, workers), make()
        opened = time.perf_counter() - t0
        port = _free_port(5007, "127.0.0.1")
        server = uvicorn.Server(uvicorn.Config(Locked(app, key), host="127.0.0.1", port=port,
                                               log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            while not server.started:
                if not thread.is_alive():
                    raise SystemExit("atmo3d bench: the service did not start")
                time.sleep(0.05)
            ask = Client(port, key)
            run = json.loads(ask("/api/run"))
            nt = len(run["times"])
            t = max(0, min(nt - 1, nt // 2 if args.time is None else args.time))
            say(f"atmo3d bench: {run['model']} {run['path']}\n  {nt} times, {workers} "
                f"reader(s), cache {cache:.0f} GB, opened in {opened:.2f} s\n\n"
                f"{'request':<44}{'wall':>8}{'job':>8}{'read':>8}{'MB':>8}{'reads':>6}")
            rows = []
            for label, url, query, body, cold in requests(run, t, args.steps, args.field, args.no_3d):
                if cold:
                    ask("/api/cache/clear", method="POST", source_id=run["source"])
                t0 = time.perf_counter()
                row = dict(label=label)
                try:
                    got = ask(url, body, **query)
                    row.update(wall=round(time.perf_counter() - t0, 4), bytes=len(got))
                    if url == "/api/map":
                        row.update(_head(got)["server"])
                except (RuntimeError, OSError) as e:
                    row["error"] = str(e)
                rows.append(row)
                say(f"{label[:43]:<44}" + (row.get("error") or "".join(
                    f"{'-' if row.get(c) is None else format(row[c], '.3f'):>8}" for c in ("wall", "job", "read"))
                    + f"{row['bytes'] / 1e6:>8.2f}{row.get('disk_reads', '-'):>6}"))
        finally:
            server.should_exit = True
            thread.join(10)
    return dict(info=dict(run=path, version="v3", open_s=round(opened, 3), cache_gb=cache,
                          workers=workers, cpus=config.job_cpus()), rows=rows)


def parser():
    from ..core import models
    ap = argparse.ArgumentParser(prog="atmo3d bench", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", nargs="?", default=None, help="directory containing model output")
    ap.add_argument("--report", metavar="FILE", help="print the summary of a timing log instead")
    ap.add_argument("--demo", nargs="?", const="cm1", choices=models.demo_keys(), metavar="MODEL",
                    help="use a demo run of a data type (default: CM1's real supercell)")
    ap.add_argument("--model", default=models.AUTO, choices=[models.AUTO, *models.MODELS])
    ap.add_argument("--config", default=None, help="settings file")
    ap.add_argument("--cache-gb", type=float, default=None)
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--maxpix", type=int, default=None)
    ap.add_argument("--field", default=None, help="map fill to use (default: the app's)")
    ap.add_argument("--time", type=int, default=None,
                    help="first output index (default: the middle of the run)")
    ap.add_argument("--steps", type=int, default=4,
                    help="time steps to take, each reading a new time (default 4)")
    ap.add_argument("--no-3d", action="store_true", help="skip the 3D view")
    ap.add_argument("--out", default=None,
                    help="results file (default: bench-DATE.json in the cache folder)")
    return ap


def main(argv=None):
    args = parser().parse_args(argv)
    if args.report:
        from ..core import timing
        timing.summarize(args.report)
        return 0
    if args.config:
        config.load(args.config)
    for name, flag in (("cache_gb", "--cache-gb"), ("workers", "--workers"), ("maxpix", "--maxpix")):
        if getattr(args, name) is not None:
            config.override(name, getattr(args, name), flag)
    if args.demo:
        from ..core import models
        args.run = models.make_demo(args.demo, os.path.join(config.expand(config.get("cache_dir")), "demo"))
    if not args.run:
        parser().error("give a run folder (or --demo, or --report FILE)")
    # (named now: play() points the cache folder at one of its own)
    out = args.out or config.cache_dir("timing", time.strftime("bench-%Y%m%d-%H%M%S.json"))
    if args.model != "auto":
        from ..registry import choose
        choose(config.expand(args.run), args.model)
    res = play(config.expand(args.run), args)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1)
    print(f"\natmo3d bench: results in {out}")
    from ..core import pool
    pool.close()
    return 0
