"""atmo3d [RUN] [options]: the service and its browser interface.

With no RUN it opens the default_run setting, else the welcome browser, which lists
the runs under runs_root (several roots allowed) and opens one. --demo opens a real CM1
supercell.
It serves the built client (frontend/, npm run build) and the API, on 127.0.0.1 by
default; reach it from a laptop through the SSH tunnel it prints. Ctrl+C stops it
cleanly: open requests are cancelled and the readers shut down."""

import argparse
import os
import sys
import time


def summary(cache, workers):
    """The startup resource line: what this job has and what the service will use."""
    from .. import config
    return (f"atmo3d: {config.job_cpus()} CPUs, {config.job_memory_gb():.0f} GB memory; "
            f"3D cache {cache:g} GB, {workers} reader(s)")


def main(argv=None):
    from ..__main__ import __doc__ as commands
    ap = argparse.ArgumentParser(prog="atmo3d", description=__doc__, epilog=commands,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", nargs="*", help="run folder (default: the default_run setting, "
                    "else pick one in the welcome browser); several with --public")
    ap.add_argument("--demo", action="store_true", help="open the CM1 demo run")
    ap.add_argument("--public", action="store_true",
                    default=os.environ.get("ATMO3D_PUBLIC", "") not in ("", "0"),
                    help="a view-only server for a public demo of the runs given (or --demo's), "
                         "with no key; behind a proxy, set ATMO3D_ORIGINS to its host name "
                         "(also: ATMO3D_PUBLIC=1)")
    ap.add_argument("--config", default=None, help="settings file (default: $ATMO3D_CONFIG, "
                    "else ~/.config/atmo3d/config.toml)")
    ap.add_argument("--port", type=int, default=None,
                    help="server port (default: the port setting, 5006; the next free one if it is taken)")
    ap.add_argument("--address", default="127.0.0.1",
                    help="bind address (127.0.0.1 is right for JupyterHub and SSH tunnels)")
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--maxpix", type=int, default=None,
                    help="largest map size sent per axis, in pixels (default: the maxpix setting)")
    ap.add_argument("--model", default=None,
                    help="data type reading RUN when detection picks the wrong one (cm1, wofs, ...)")
    ap.add_argument("--cache-gb", type=float, help="3D cache size in GiB (default: the cache_gb setting)")
    ap.add_argument("--timing", metavar="FILE", help="log how long each map update takes to FILE "
                    "(summary: atmo3d bench --report FILE)")
    ap.add_argument("--builtin-pdecomp", action="store_true",
                    help="use the built-in pressure solver for this session")
    a = ap.parse_args(argv)
    runs = a.run
    if len(runs) > 1 and not a.public:
        ap.error("give one run (several runs are for --public)")
    a.run = runs[0] if runs else None
    from .. import config
    from ..__main__ import _free_port, access_lines
    if a.config:
        config.load(a.config)
    if config.read_error():
        print(f"atmo3d: could not read the settings ({config.read_error()}); using defaults",
              flush=True)
    if a.maxpix is not None:
        config.override("maxpix", a.maxpix, "--maxpix")
    if a.builtin_pdecomp:
        config.override("pdecomp_script", "", "--builtin-pdecomp")
    from ..core import models
    path = a.run and config.expand(a.run)
    if a.demo:  # (copied into the cache once)
        path = models.make_demo("cm1", os.path.join(config.expand(config.get("cache_dir")), "demo"))
        config.override("runs_root", [os.path.dirname(path)], "--demo")
    elif path and not os.path.isdir(path):
        raise SystemExit(f"atmo3d: no folder {path}")
    if a.public:
        from .. import public
        public.start([path] if a.demo else runs)
        path = public.RUNS[0]
    if a.model:
        models.load()
        try:
            models.get(a.model)
        except ValueError as e:
            raise SystemExit(f"atmo3d: --model: {e}")
        if not path:
            raise SystemExit("atmo3d: --model needs RUN")
        from ..registry import choose
        choose(path, a.model)
    if not path and config.get("default_run"):
        path = config.expand(config.get("default_run"))
        if not os.path.isdir(path):
            print(f"atmo3d: default_run {path} is missing; pick a run in the browser", flush=True)
            path = None

    import uvicorn

    from . import create_app
    from .key import Locked, make
    key = None if a.public else make()
    cache = config.cache_gb()[0] if a.cache_gb is None else a.cache_gb
    workers = config.workers()[0] if a.workers is None else a.workers
    from ..core import pool
    from ..core.run import MAX_READERS
    pool.warm(min(workers, MAX_READERS))
    print(summary(cache, workers), flush=True)
    t0 = time.time()
    try:
        app = create_app(path, cache, workers, a.timing)
    except Exception as e:  # noqa: BLE001
        if a.run or a.demo:
            raise SystemExit(f"atmo3d: could not open {path}: {e}")
        print(f"atmo3d: default_run {path} could not be opened ({e}); pick a run in the browser",
              flush=True)
        app = create_app(None, cache, workers, a.timing)
        path = None
    print(f"atmo3d: opened {path} [{time.time() - t0:.1f}s]" if path else
          "atmo3d: no run given: the browser opens at the dataset list "
          f"({len(config.get('runs_root') or [])} root(s) in runs_root)", flush=True)
    port = _free_port(config.get("port") if a.port is None else a.port, a.address)
    if a.public:
        from .. import public
        print("\nOpen atmo3d:\n" + "\n".join(access_lines(port)) + "\n", flush=True)
        print(f"PUBLIC mode: {len(public.RUNS)} run(s), view only, no key, at most "
              f"{public.MAX_SESSIONS} visitors, idle pages closed after "
              f"{public.IDLE_MINUTES:g} min.", flush=True)
    else:
        print("\nOpen atmo3d:\n" + "\n".join(access_lines(port, f"/?key={key}")) + "\n", flush=True)
        print("The key in the link keeps other users of this machine out: don't share it.", flush=True)
    print("Ctrl+C stops the service. Closing the browser ends that page's requests.", flush=True)
    # (uvicorn turns Ctrl+C / SIGTERM into a graceful shutdown: requests in flight see the
    # disconnect and cancel their reads)
    uvicorn.run(app if a.public else Locked(app, key), host=a.address, port=port, log_level="warning",
                timeout_graceful_shutdown=5)
    pool.close()
    print("atmo3d: stopped", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
