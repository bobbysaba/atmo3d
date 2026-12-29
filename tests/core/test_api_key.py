"""The service's key (atmo3d.api.key): nothing is served without it."""
import pytest

pytest.importorskip("fastapi")


@pytest.fixture
def client():
    from fastapi import FastAPI, WebSocket
    from fastapi.testclient import TestClient
    from atmo3d.api.key import Locked
    app = FastAPI()
    app.get("/")(lambda: "page")
    app.post("/api/x")(lambda: "done")

    @app.websocket("/api/events")
    async def events(ws: WebSocket):
        await ws.accept()
        await ws.close()
    return TestClient(Locked(app, "k" * 32), base_url="http://localhost", follow_redirects=False)


def test_only_the_printed_link_lets_a_browser_in(client):
    from starlette.websockets import WebSocketDisconnect
    for ask in (lambda: client.get("/"), lambda: client.get("/?key=wrong"), lambda: client.post("/api/x"),
                lambda: client.post("/api/x?key=" + "k" * 32)):
        assert ask().status_code == 403 and not client.cookies
    assert "link" in client.post("/api/x").json()["detail"]
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("ws://localhost/api/events"):
            pass

    r = client.get("/?key=" + "k" * 32 + "&a=1")
    assert r.status_code == 303 and r.headers["location"] == "./?a=1"
    assert "HttpOnly" in r.headers["set-cookie"] and "SameSite=Lax" in r.headers["set-cookie"]
    assert client.get("/").json() == "page" and client.post("/api/x").json() == "done"
    with client.websocket_connect("ws://localhost/api/events"):
        pass

    name = next(iter(client.cookies))
    client.cookies.clear()
    client.cookies.set(name, "wrong")
    assert client.get("/").status_code == 403


def test_a_key_of_your_own_is_long_enough(monkeypatch, capsys):
    from atmo3d.api import key
    monkeypatch.delenv(key.NAME, raising=False)
    assert key.make() != key.make()
    monkeypatch.setenv(key.NAME, "short;")
    with pytest.raises(SystemExit) as e:
        key.make()
    assert "short" not in str(e.value)
