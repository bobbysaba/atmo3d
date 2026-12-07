"""atmo3d command-line entry point:  python -m atmo3d RUN_DIR [options]

    atmo3d render FIGURE [--run PATH ...] [options]   draws a saved figure or template
                                                      without the viewer (atmo3d render -h)
    atmo3d export RUN --fields A,B [options]         writes fields to netCDF without the
                                                      viewer (atmo3d export -h)
    atmo3d export RUN --parcels SET [options]        writes a saved parcel set's
                                                      trajectories to netCDF or CSV
    atmo3d bench RUN [options]                       times the viewer's updates without
                                                      a browser (atmo3d bench -h)"""

import argparse
import os
import socket
import sys
import time


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["render"]:  # (a run folder named "render": ./render)
        from .figures.batch import main as render
        return render(argv[1:])
    if argv[:1] == ["export"]:  # (likewise: ./export)
        from .core.export import main as export
        return export(argv[1:])
    if argv[:1] == ["bench"]:  # (likewise: ./bench)
        from .bench import main as bench
        return bench(argv[1:])
    ap = argparse.ArgumentParser(prog="atmo3d", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", nargs="*", default=None,
                    help="directory containing model output (default: the "
                         "default_run setting, else pick one in the browser); with "
                         "--public, the runs the demo shows (one or more)")
    from .core import models
    from .core.models import AUTO, MODELS
    ap.add_argument("--model", default=AUTO, choices=[AUTO, *MODELS],
                    help="the model whose output RUN holds (default: auto, detected "
                         "from the files)")
    ap.add_argument("--config", default=None,
                    help="settings file (default: $ATMO3D_CONFIG, else "
                         "~/.config/atmo3d/config.toml)")
    ap.add_argument("--port", type=int, default=None,
                    help="server port (default: the port setting, 5006; the next free "
                         "port is used if it is taken)")
    ap.add_argument("--cache-gb", type=float, default=None,
                    help="memory budget for cached 3D fields (default: ~40%% of the job's "
                         "memory, max 48)")
    ap.add_argument("--workers", type=int, default=None,
                    help="parallel reader processes (default: CPUs in this job, max 16)")
    ap.add_argument("--maxpix", type=int, default=None,
                    help="max map pixels sent per axis (zoom in for full resolution)")
    ap.add_argument("--pdecomp-script", default=None,
                    help="pressure-decomposition script run for times whose files lack "
                         "p_b/p_l/p_nl (default: the pdecomp_script setting)")
    ap.add_argument("--demo", nargs="?", const="cm1", choices=models.demo_keys(), metavar="MODEL",
                    help="open a demo run of a data type: CM1 (the default: a real "
                         "supercell that ships with the repository) or WoFS (a synthetic "
                         "ensemble written once to the cache folder)")
    ap.add_argument("--public", action="store_true",
                    default=os.environ.get("ATMO3D_PUBLIC", "") not in ("", "0"),
                    help="a view-only server for a public demo: shows only the runs "
                         "given (or --demo's), saves nothing outside the cache folder, "
                         "runs no figure code and no whole-run jobs, coarser 3D scenes, "
                         "a few visitors at once (also: ATMO3D_PUBLIC=1; see the docs' "
                         "Host a public demo page)")
    ap.add_argument("--address", default="127.0.0.1",
                    help="bind address (127.0.0.1 is right for JupyterHub and SSH tunnels)")
    ap.add_argument("--timing", nargs="?", const="auto", default=None, metavar="FILE",
                    help="log how long each map, sounding, cross-section and 3D update "
                         "takes, browser included, to FILE (default: timing-DATE.jsonl in "
                         "the cache folder); summary: atmo3d bench --report FILE")
    args = ap.parse_args(argv)
    runs = list(args.run or [])
    if len(runs) > 1 and not args.public:
        ap.error("give one run (several runs are for --public)")
    args.run = runs[0] if runs else None

    from . import config
    if args.config:
        config.load(args.config)
    for name, flag in (("port", "--port"), ("cache_gb", "--cache-gb"),
                       ("workers", "--workers"), ("maxpix", "--maxpix"),
                       ("pdecomp_script", "--pdecomp-script")):
        val = getattr(args, name)
        if val is not None:
            config.override(name, val, flag)
    if args.demo:
        root = os.path.join(config.expand(config.get("cache_dir")), "demo")
        try:
            args.run = models.make_demo(args.demo, root)
        except FileNotFoundError as e:
            raise SystemExit(f"atmo3d: {e}")
        print(f"atmo3d: demo run in {args.run}", flush=True)
        # (a run folder holding several runs, e.g. WoFS members: itself, else its folder)
        config.override("runs_root", [args.run if models.parts(args.run)
                                      else os.path.dirname(args.run)], "--demo")
        runs = runs or [args.run]
    if args.public:
        _public(runs)
    if config.read_error():
        print(f"atmo3d: could not read the settings ({config.read_error()}); "
              "using defaults until they are saved again", flush=True)
    from .registry import Registry
    from .viewer.app import create_app
    import panel as pn

    cache, cache_how = config.cache_gb()
    workers, _ = config.workers()
    start = args.run or config.get("default_run") or None
    if start:
        start = config.expand(start)
    t0 = time.time()
    from .core import pool
    from .core.run import MAX_READERS
    pool.warm(min(workers, MAX_READERS))  # (the readers start while the run is opened)
    reg = Registry(start, cache, workers, model=args.model)
    if start:
        try:
            run, fields = reg.get()
            # (a grid's size; a Source, e.g. radar volumes, has none)
            size = (f"{run.ni}x{run.nj}x{run.nk}, "
                    if all(hasattr(run, a) for a in ("ni", "nj", "nk")) else "")
            print(f"atmo3d: {run.model_label}, {len(run.times)} times, {size}"
                  f"{len(fields.defs)} fields, cache {cache:.0f} GB, {run.workers} "
                  f"reader(s) [{time.time() - t0:.1f}s]", flush=True)
        except Exception as e:  # noqa: BLE001
            if args.run:
                raise
            print(f"atmo3d: default_run {start} could not be opened ({e}); pick a run "
                  "in the browser", flush=True)
            reg.default = None
    else:
        print(f"atmo3d: no run given, pick one in the browser (cache {cache:.0f} GB, "
              f"{cache_how})", flush=True)
    if config.needs_setup():
        print(f"atmo3d: first run: the browser asks for your settings "
              f"({config.config_path()})", flush=True)

    if args.timing:
        from .viewer import timing
        path = args.timing
        if path == "auto":
            path = config.cache_dir("timing", time.strftime("timing-%Y%m%d-%H%M%S.jsonl"))
        path = timing.start(path, reg.get()[0] if start and reg.default else None)
        print(f"atmo3d: timing every update into {path}\n"
              f"         (keep the tab in front; summary: atmo3d bench --report {path})",
              flush=True)
    port = _free_port(config.get("port"), args.address)
    host, user = socket.getfqdn(), os.environ.get("USER", "you")
    print("\nOpen the viewer:", flush=True)
    print(f"  This machine:  http://localhost:{port}/atmo3d")
    prefix = os.environ.get("JUPYTERHUB_SERVICE_PREFIX")
    if prefix:
        hub = (os.environ.get("JUPYTERHUB_PUBLIC_URL")
               or os.environ.get("JUPYTERHUB_PUBLIC_HUB_URL", "").removesuffix("hub/"))
        hub = hub.rstrip("/") if hub else "https://<your JupyterHub>"
        print(f"  JupyterHub:    {hub}{prefix}proxy/{port}/atmo3d")
    in_job = os.environ.get("PBS_JOBID") or os.environ.get("SLURM_JOB_ID")
    if in_job or os.environ.get("SSH_CONNECTION"):
        login = config.get("login_host") or config.submit_host() or "<login-host>"
        hop = f"-J {user}@{login} {user}@{host}" if in_job else f"{user}@{host}"
        print(f"  SSH tunnel:    ssh -N -L {port}:localhost:{port} {hop}")
        print(f"                 then open http://localhost:{port}/atmo3d")
    print(flush=True)
    if args.public:
        from . import public
        print(f"PUBLIC mode: {len(public.RUNS)} run(s), view only, at most "
              f"{public.MAX_SESSIONS} visitors, idle pages closed after "
              f"{public.IDLE_MINUTES:g} min.\n", flush=True)
    else:
        print("Switch runs from the viewer header, or add ?run=/path/to/run to the URL.\n",
              flush=True)

    def session():  # one Viewer per browser session; runs (and their caches) are shared
        return create_app(reg)

    # behind a proxy: ATMO3D_PREFIX=/demo serves the viewer at /demo/atmo3d, and
    # ATMO3D_ORIGINS=host[:port],... limits which pages may open its websocket
    # (unset: bokeh's own check, the page's own host: any other site could drive the
    # viewer, and its figure code, through a browser on this machine)
    origins = [o.strip() for o in os.environ.get("ATMO3D_ORIGINS", "").split(",") if o.strip()]
    extra = {}
    if origins:
        extra["allow_websocket_origin"] = origins
    elif args.public:
        print("atmo3d: ATMO3D_ORIGINS is not set: only pages from this server's own host "
              "may connect (behind a proxy, set it to the public host name)", flush=True)
    if os.environ.get("ATMO3D_PREFIX"):  # (bokeh rejects prefix=None)
        extra["prefix"] = os.environ["ATMO3D_PREFIX"]
    pn.serve({"atmo3d": session},
             port=port, address=args.address, show=False, title="atmo3d",
             **extra,
             websocket_max_message_size=(16 if args.public else 512) * 1024 * 1024,
             # (a public demo frees a page left for another sooner: it counts as open
             # until then, and visitors are few)
             # (bokeh's names: shorter ones were ignored, leaving its 17 s / 15 s)
             check_unused_sessions_milliseconds=2000 if args.public else 5000,
             unused_session_lifetime_milliseconds=5000 if args.public else 30000)


def _public(runs):
    """Public mode for `runs`: the checks on, and the settings that would write or run
    something elsewhere pointed at the cache or off (public.py)."""
    from . import config, public
    from .registry import is_run
    if not runs:
        raise SystemExit("atmo3d --public needs the runs to show: atmo3d --public RUN [RUN ...]")
    runs = [config.expand(r) for r in runs]
    for r in runs:
        if not is_run(r):
            raise SystemExit(f"atmo3d --public: no run in {r}")
    public.enable(runs)
    for name, value in (("figures_dir", config.cache_dir("public", "figures")),
                        ("exports_dir", config.cache_dir("public", "exports")),
                        ("radar_nexrad_dir", config.cache_dir("public", "nexrad")),
                        ("pdecomp_script", ""), ("fields_file", ""),
                        ("allow_writes_to_output", False), ("default_run", runs[0]),
                        ("runs_root", sorted({os.path.dirname(r) for r in runs}))):
        config.override(name, value, "--public")


def _free_port(port, address):
    """`port`, or the next free one above it (another user may have it on this node)."""
    for p in range(port, port + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            # (as the server binds: a restarted service must find its own port again, not
            # one taken by connections of its last run still closing)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((address, p))
            except OSError:
                continue
        if p != port:
            print(f"atmo3d: port {port} is taken, using {p}", flush=True)
        return p
    return port


if __name__ == "__main__":
    sys.exit(main())
