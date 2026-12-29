"""The service: a run's data and figures for the browser client (frontend/).

create_app makes it.  service.py holds what the requests share, routes/ the requests by
subject, maps.py the arrays of a map and the binary form they travel in.  It calls the same
science as the figures and `atmo3d render` (core/, figures/) and imports no data-type package.
"""

import json
import os

STATIC = os.path.join(os.path.dirname(__file__), "static")

# the routes a service started without a dataset answers (the welcome browser)
WELCOME_ROUTES = ("/api/run", "/api/datasets", "/api/find", "/api/details", "/api/settings", "/api/open",
                  "/api/ping", "/api/timing", "/api/config", "/api/source")

# what a public demo answers (public.py): looking at its runs. Every other route, a new one
# too, is refused; the routes check further themselves (no ensembles, the runs given only).
PUBLIC_ROUTES = {
    "GET /api/run", "GET /api/datasets", "GET /api/details", "GET /api/settings", "POST /api/refresh",
    "GET /api/geo", "GET /api/map", "POST /api/map", "GET /api/panel-times", "POST /api/soundings",
    "POST /api/updraft", "POST /api/track", "POST /api/distribution", "POST /api/series",
    "POST /api/streamline", "POST /api/reference", "POST /api/reference/tracks",
    "POST /api/reference/series", "GET /api/ping", "GET /api/performance"}


def offered(scope):
    """Whether a public demo answers this request."""
    path = scope.get("path", "")
    if not path.startswith("/api/"):
        return True  # (the page itself)
    if scope["type"] == "websocket":
        return path.startswith("/api/events/")
    method = "GET" if scope.get("method") == "HEAD" else scope.get("method")
    return f"{method} {path}" in PUBLIC_ROUTES


def create_app(path, cache_gb=4.0, workers=None, timing=None):
    """path None: start at the welcome browser; /api/open opens the first dataset."""
    from fastapi import FastAPI
    from fastapi.middleware.gzip import GZipMiddleware
    from fastapi.staticfiles import StaticFiles

    from .. import public
    from ..core import timing as tm
    from . import streams
    from .routes import compare, datasets, maps, plots, service, studio
    from .service import Service

    class Page(StaticFiles):
        """The built client.  The browser asks for the page itself each time, so that a new build shows
        at once; the files it names carry a hash of their content and may be kept."""
        def file_response(self, full_path, *args, **kwargs):
            response = super().file_response(full_path, *args, **kwargs)
            if str(full_path).endswith(".html"):
                response.headers["cache-control"] = "no-cache"
            return response

    svc = Service(path, cache_gb, workers, timing)
    if timing:
        svc.timing = tm.start(timing, svc.current.run if svc.current else None)

    # (a public demo: no API pages either)
    app = FastAPI(title="atmo3d", **dict.fromkeys(
        ("docs_url", "redoc_url", "openapi_url") if public.ACTIVE else ()))
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=1)

    class CountRequests:
        """Plain ASGI (not BaseHTTPMiddleware, which can hide client disconnects from
        cancellable requests)."""
        def __init__(self, inner):
            self.inner = inner

        async def __call__(self, scope, receive, send):
            path = scope.get("path", "")
            if public.ACTIVE and scope["type"] in ("http", "websocket") and not offered(scope):
                if scope["type"] == "websocket":
                    return await send({"type": "websocket.close", "code": 1008})
                await send({"type": "http.response.start", "status": 403,
                            "headers": [(b"content-type", b"application/json")]})
                return await send({"type": "http.response.body",
                                   "body": json.dumps(dict(detail=public.WHY)).encode()})
            if svc.current is None and path.startswith("/api/") and path not in WELCOME_ROUTES:
                if scope["type"] == "websocket":
                    return await send({"type": "websocket.close", "code": 1008})
                body = json.dumps(dict(detail="Open a dataset first", welcome=True)).encode()
                await send({"type": "http.response.start", "status": 409,
                            "headers": [(b"content-type", b"application/json")]})
                return await send({"type": "http.response.body", "body": body})
            if scope["type"] != "http" or not path.startswith("/api/") or path == "/api/performance":
                return await self.inner(scope, receive, send)
            svc.busy += 1  # (one event loop thread: no lock needed)
            try:
                await self.inner(scope, receive, send)
            finally:
                svc.busy -= 1

    app.add_middleware(CountRequests)
    streams.register(app, svc.regional_run, svc.check_output)
    for routes in (datasets, compare, plots, maps, studio, service):
        routes.register(app, svc)
    if os.path.isdir(STATIC):
        app.mount("/", Page(directory=STATIC, html=True), name="static")
    return app
