"""The service in public mode (atmo3d --public RUN ...): every route decided, no key,
a few visitors at once, idle pages closed, and each new visitor on the first run given."""
import os
import shutil

import pytest

pytest.importorskip("fastapi")

from atmo3d import config, public  # noqa: E402

# Every route the service registers that a public demo refuses. The rest are api.PUBLIC_ROUTES:
# a route in neither fails test_every_route_is_decided, so a new route needs a decision.
REFUSED = {
    "GET /api/config", "POST /api/config", "POST /api/open", "POST /api/find",
    "POST /api/user-fields", "POST /api/cache/clear", "POST /api/timing",
    "POST /api/preload", "POST /api/soundings/preload", "POST /api/tool", "POST /api/source",
    "GET /api/pressure", "POST /api/pressure", "POST /api/figure",
    "GET /api/parcels/choices", "POST /api/parcels/select", "POST /api/parcels/export",
    "POST /api/parcels/save", "POST /api/parcels/tendency", "POST /api/parcels/history",
    "POST /api/ensemble", "POST /api/ensemble/series", "POST /api/ensemble/track",
    "POST /api/ensemble/tracks",
    "GET /api/studio/check", "GET /api/studio/doc", "GET /api/studio/export",
    "GET /api/studio/file", "GET /api/studio/find", "GET /api/studio/image",
    "GET /api/studio/inspect", "GET /api/studio/job", "GET /api/studio/preview",
    "GET /api/studio/runs", "GET /api/studio/saved", "GET /api/studio/values",
    "POST /api/studio/edit", "POST /api/studio/open", "POST /api/studio/save",
    "POST /api/studio/send", "POST /api/studio/step", "POST /api/studio/stop"}
EVENTS = "WEBSOCKET /api/events/{session}"
HOST = "demo.example.org"  # (the proxy's public name: not a local request)


@pytest.fixture
def runs(demo_run, tmp_path):
    other = str(tmp_path / "other")
    shutil.copytree(demo_run, other)
    return [os.path.realpath(demo_run), os.path.realpath(other)]


@pytest.fixture
def app(runs, monkeypatch):
    from atmo3d.api import create_app
    monkeypatch.setattr("atmo3d.registry.remember", lambda path: None)
    public.enable(runs, max_sessions=2, idle_minutes=10)
    try:
        yield create_app(runs[0], 0.5, 1)
    finally:
        public.disable()


def visitor(app):
    from fastapi.testclient import TestClient
    return TestClient(app, base_url=f"http://{HOST}")


def registered(app):
    from starlette.routing import Mount
    for route in app.routes:
        if not isinstance(route, Mount):
            for method in (getattr(route, "methods", None) or {"WEBSOCKET"}) - {"HEAD"}:
                yield f"{method} {route.path}"


def test_every_route_is_decided(app):
    from atmo3d.api import PUBLIC_ROUTES
    assert not PUBLIC_ROUTES & REFUSED
    assert set(registered(app)) == PUBLIC_ROUTES | REFUSED | {EVENTS}


def test_refused_routes_answer_why(app):
    client = visitor(app)
    for route in REFUSED | {"GET /api/not-a-route", "GET /docs", "GET /openapi.json"}:
        method, path = route.split(" ")
        reply = client.request(method, path)
        assert reply.status_code in (403, 404), route
        if path.startswith("/api/"):
            assert reply.status_code == 403 and reply.json()["detail"] == public.WHY, route


def test_views_pass_from_a_public_host(app, runs):
    client = visitor(app)
    from atmo3d.api import PUBLIC_ROUTES
    for route in PUBLIC_ROUTES:  # (without their parameters: 422, never refused)
        method, path = route.split(" ")
        assert client.request(method, path).status_code != 403, route
    info = client.get("/api/run").json()
    assert info["public"] and info["tools"] == [] and not info["native_parcels"]
    assert info["capabilities"].get("pdecomp") in (None, False)
    source = info["source"]
    # linked maps and a comparison: views (require_local(view=True))
    client.get("/api/datasets")
    times = client.get("/api/panel-times", params=dict(source_id=source, folder=runs[1]))
    assert times.status_code == 200 and times.json()["times"] == info["times"]
    assert client.post("/api/reference", params=dict(source_id=source, folder=runs[1])).status_code == 200
    assert client.get("/api/map", params=dict(source_id=source, t=0, maxpix=40)).status_code == 200


def test_only_the_runs_given(app, runs, tmp_path):
    client = visitor(app)
    assert sorted(client.get("/api/datasets").json()["paths"]) == sorted(runs)
    source = client.get("/api/run").json()["source"]
    elsewhere = str(tmp_path / "elsewhere")
    shutil.copytree(runs[0], elsewhere)
    for folder in (elsewhere, os.path.dirname(runs[0])):
        assert client.post("/api/refresh", params=dict(source_id=source, folder=folder)).status_code == 404
        assert client.get("/api/details", params=dict(folder=folder)).status_code == 404
        assert client.get("/api/settings", params=dict(folder=folder, source_id=source)).status_code == 409
    # the namelist of a run given: a view
    assert client.get("/api/settings", params=dict(folder=runs[0], source_id=source)).status_code == 200
    # reloading a run is off; switching to another run given is on
    assert client.post("/api/refresh", params=dict(source_id=source)).status_code == 403


def test_a_new_visitor_starts_on_the_first_run(app, runs):
    first, second = visitor(app), visitor(app)
    source = first.get("/api/run").json()["source"]
    first.get("/api/datasets")
    moved = first.post("/api/refresh", params=dict(source_id=source, folder=runs[1])).json()
    assert moved["path"] == runs[1]
    assert second.get("/api/run").json()["path"] == runs[0]  # (not the run opened last)
    assert first.get("/api/run", params=dict(source_id=moved["source"])).json()["path"] == runs[1]


def test_a_few_visitors_at_once(app):
    a, b, c = visitor(app), visitor(app), visitor(app)
    assert a.get("/api/run").status_code == 200
    assert a.get("/api/run").status_code == 200  # (a second tab: the same visitor)
    assert b.get("/api/run").status_code == 200
    busy = c.get("/api/run")
    assert busy.status_code == 503 and busy.json()["busy"] and "busy" in busy.json()["detail"]
    assert public.open_sessions() == 2


def test_idle_pages_close_and_free_their_place(app, monkeypatch):
    from atmo3d.api.service import IDLE
    a, b, c = visitor(app), visitor(app), visitor(app)
    source = a.get("/api/run").json()["source"]
    b.get("/api/run")
    assert a.get("/api/ping", params=dict(source_id=source)).status_code == 200
    monkeypatch.setattr(public, "IDLE_MINUTES", -1)  # (every page is now idle; not 0: Windows' clock is coarse)
    reply = a.get("/api/geo", params=dict(source_id=source))
    assert reply.status_code == 409 and reply.json()["detail"] == IDLE
    assert c.get("/api/run").status_code == 200  # (the idle pages were swept)


def test_a_page_that_never_connects_frees_its_place(app, monkeypatch):
    a, b, c = visitor(app), visitor(app), visitor(app)
    source = a.get("/api/run").json()["source"]
    with a.websocket_connect(f"ws://{HOST}/api/events/s1?source_id={source}"):
        b.get("/api/run")  # (a bot: no event socket)
        assert c.get("/api/run").status_code == 503
        monkeypatch.setattr(public, "CONNECT_SECONDS", -1)
        assert c.get("/api/run").status_code == 200
        assert public.counted(source)  # (a's page is connected: kept)


def test_events_only_from_the_demo_page(app, monkeypatch):
    from starlette.websockets import WebSocketDisconnect
    client = visitor(app)
    source = client.get("/api/run").json()["source"]
    url = f"ws://{HOST}/api/events/s1?source_id={source}"
    with client.websocket_connect(url, headers={"origin": f"https://{HOST}"}):
        pass
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(url, headers={"origin": "https://elsewhere.example"}):
            pass
    monkeypatch.setenv("ATMO3D_ORIGINS", "bobbysaba.com")  # (behind a proxy: its name only)
    with client.websocket_connect(url, headers={"origin": "https://bobbysaba.com"}):
        pass


def test_launcher_drops_the_key_in_public_mode_only(runs, monkeypatch):
    from atmo3d.api import __main__ as launcher
    from atmo3d.api.key import Locked
    served = []
    monkeypatch.setattr("uvicorn.run", lambda app, **kw: served.append(app))
    monkeypatch.setattr("atmo3d.core.pool.warm", lambda n: None)
    monkeypatch.setattr("atmo3d.core.pool.close", lambda: None)
    monkeypatch.setattr("atmo3d.registry.remember", lambda path: None)
    monkeypatch.setitem(config._state, "cli", dict(config._state["cli"]))  # (undo --public's settings)
    monkeypatch.delenv("ATMO3D_PUBLIC", raising=False)
    with pytest.raises(SystemExit):
        launcher.main([*runs])  # (several runs are for --public)
    try:
        launcher.main(["--public", *runs, "--cache-gb", "0.5", "--workers", "1"])
        assert public.ACTIVE and public.RUNS == tuple(runs)
    finally:
        public.disable()
    launcher.main([runs[0], "--cache-gb", "0.5", "--workers", "1"])
    assert not isinstance(served[0], Locked) and isinstance(served[1], Locked)
