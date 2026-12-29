"""atmo3d doctor: check this environment before a session (plan 15.1).

Each check prints ok, warn or FAIL with one line of advice. Nothing is changed, nothing
is downloaded and no run is opened. Exit status 1 when any check fails."""

import argparse
import importlib
import importlib.metadata as md
import os
import socket
import sys

# (module, distribution) the service and its readers import
REQUIRED = (("numpy", "numpy"), ("scipy", "scipy"), ("xarray", "xarray"),
            ("netCDF4", "netCDF4"), ("matplotlib", "matplotlib"), ("pyproj", "pyproj"),
            ("fastapi", "fastapi"), ("uvicorn", "uvicorn"), ("websockets", "websockets"))


def checks(port=None):
    """(status, name, message) for each check: status ok | warn | fail."""
    from . import config
    from .api import STATIC
    port = config.get("port") if port is None else port
    out = []
    ok = sys.version_info >= (3, 11)
    out.append(("ok" if ok else "fail", "Python", f"{sys.version.split()[0]} at {sys.executable}"
                + ("" if ok else ": atmo3d needs Python 3.11 or newer")))
    for module, dist in REQUIRED:
        try:
            importlib.import_module(module)
            out.append(("ok", module, md.version(dist)))
        except Exception as e:  # noqa: BLE001 (any import failure is the finding)
            out.append(("fail", module, f"cannot import ({e}): reinstall with environment.yml"))
    index = os.path.join(STATIC, "index.html")
    out.append(("ok", "Browser interface", STATIC) if os.path.isfile(index) else
               ("fail", "Browser interface", f"{index} is missing: run npm run build in frontend/"))
    from .core import models
    kinds = [k for k in models.MODELS]
    out.append(("ok" if kinds else "fail", "Data types",
                ", ".join(kinds) if kinds else "none registered: install a data-type package"))
    if config.read_error():
        out.append(("fail", "Settings", f"{config.config_path()}: {config.read_error()}"))
    else:
        bad = config.problems()
        out.append(("warn" if bad else "ok", "Settings",
                    "; ".join(f"{k}: {m}" for k, m in bad.items()) if bad else
                    config.config_path() if config.exists() else "defaults (no settings file yet)"))
    cache = config.expand(config.get("cache_dir"))
    try:
        os.makedirs(cache, exist_ok=True)
        writable = os.access(cache, os.W_OK)
    except OSError:
        writable = False
    out.append(("ok" if writable else "fail", "Cache folder", cache if writable else
                f"{cache} is not writable: set cache_dir"))
    roots = [config.expand(r) for r in config.get("runs_root") or []]
    missing = [r for r in roots if not os.path.isdir(r)]
    out.append(("warn" if missing or not roots else "ok", "Dataset roots",
                "none set: the welcome browser lists nothing until runs_root is set" if not roots
                else f"missing: {', '.join(missing)}" if missing else ", ".join(roots)))
    gb, how = config.cache_gb()
    n, whow = config.workers()
    out.append(("ok", "Resources", f"{config.job_cpus()} CPUs, {config.job_memory_gb():.0f} GB "
                f"memory; 3D cache {gb:.0f} GB ({how}); {n} readers ({whow})"))
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            out.append(("ok", "Port", f"{port} is free"))
        except OSError:
            out.append(("warn", "Port", f"{port} is taken: atmo3d moves to the next free port"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="atmo3d doctor", description=__doc__)
    ap.add_argument("--port", type=int, default=None, help="the port to check (default: the port setting)")
    a = ap.parse_args(argv)
    results = checks(a.port)
    mark = {"ok": "ok  ", "warn": "warn", "fail": "FAIL"}
    for status, name, message in results:
        print(f"{mark[status]}  {name}: {message}")
    failed = sum(s == "fail" for s, _, _ in results)
    print(f"\n{failed} problem(s) found." if failed else "\nReady.")
    return 1 if failed else 0
