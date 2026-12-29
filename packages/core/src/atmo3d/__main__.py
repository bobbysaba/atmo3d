"""atmo3d command-line entry point.

    atmo3d [RUN] [options]                            starts the browser app on a run folder
    atmo3d render FIGURE [--run PATH ...] [options]   draws a saved figure or template
                                                      without the browser (atmo3d render -h)
    atmo3d export RUN --fields A,B [options]          writes fields to netCDF without the
                                                      browser (atmo3d export -h)
    atmo3d export RUN --parcels SET [options]         writes a saved parcel set's
                                                      trajectories to netCDF or CSV
    atmo3d bench RUN [options]                        times the app's requests on this
                                                      machine (atmo3d bench -h)
    atmo3d doctor                                     checks this environment, settings,
                                                      dataset roots, resources and port"""

import os
import socket
import sys


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["render"]:
        from .figures.batch import main as render
        return render(argv[1:])
    if argv[:1] == ["export"]:
        from .core.export import main as export
        return export(argv[1:])
    if argv[:1] == ["bench"]:
        from .api.bench import main as bench
        return bench(argv[1:])
    if argv[:1] == ["doctor"]:
        from .doctor import main as doctor
        return doctor(argv[1:])
    from .api.__main__ import main as app  # (a run folder named "render": ./render)
    return app(argv)


def access_lines(port, page="/"):
    """How to reach a server on `port` here: this machine, JupyterHub's proxy and the SSH
    tunnel (with a jump through the login node inside a batch job)."""
    from . import config
    host, user = socket.getfqdn(), os.environ.get("USER", "you")
    lines = [f"  This machine:  http://localhost:{port}{page}"]
    prefix = os.environ.get("JUPYTERHUB_SERVICE_PREFIX")
    if prefix:
        hub = (os.environ.get("JUPYTERHUB_PUBLIC_URL")
               or os.environ.get("JUPYTERHUB_PUBLIC_HUB_URL", "").removesuffix("hub/"))
        hub = hub.rstrip("/") if hub else "https://<your JupyterHub>"
        lines.append(f"  JupyterHub:    {hub}{prefix}proxy/{port}{page}")
    in_job = os.environ.get("PBS_JOBID") or os.environ.get("SLURM_JOB_ID")
    if in_job or os.environ.get("SSH_CONNECTION"):
        login = config.get("login_host") or config.submit_host() or "<login-host>"
        hop = f"-J {user}@{login} {user}@{host}" if in_job else f"{user}@{host}"
        lines += [f"  SSH tunnel:    ssh -N -L {port}:localhost:{port} {hop}",
                  f"                 then open http://localhost:{port}{page}"]
    return lines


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
