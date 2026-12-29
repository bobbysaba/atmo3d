"""The service's key. A shared login node lets every user reach 127.0.0.1, so the address alone keeps
nobody out: the link printed at the start carries a key, which its first page keeps as a cookie, and
every other request without it is refused (pages, data and the WebSocket alike)."""
import hashlib
import json
import os
import re
import secrets
from urllib.parse import parse_qsl, urlencode

NAME = "ATMO3D_KEY"  # (set it to keep one key, and so one bookmark, across restarts)
WHY = "Open atmo3d with the link it printed when it started: that link carries this session's key."


def make():
    key = os.environ.get(NAME) or secrets.token_urlsafe(24)
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,}", key):  # (never printed: it is a secret)
        raise SystemExit(f"atmo3d: {NAME} needs at least 16 letters, digits, - or _")
    return key


class Locked:
    """An ASGI app behind `key`."""

    def __init__(self, app, key):
        self.app, self.key = app, key
        # (named by the key: localhost's cookies are shared by every port, so by every atmo3d)
        self.cookie = "atmo3d-" + hashlib.sha256(key.encode()).hexdigest()[:12]

    def _same(self, given):
        return secrets.compare_digest(given.encode("utf-8", "replace"), self.key.encode())

    def _has_cookie(self, scope):
        given = (part.strip().partition("=") for name, value in scope.get("headers") or []
                 if name == b"cookie" for part in value.decode("latin-1").split(";"))
        return any(name == self.cookie and self._same(value) for name, _, value in given)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan" or self._has_cookie(scope) and b"key=" not in scope["query_string"]:
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        query = parse_qsl(scope["query_string"].decode("latin-1"), keep_blank_values=True)
        # (only a page's own address takes the key: never an API route's)
        if scope["method"] == "GET" and not scope["path"].startswith("/api/") \
                and any(k == "key" and self._same(v) for k, v in query):
            rest = urlencode([(k, v) for k, v in query if k != "key"])
            # (no Path: under JupyterHub's proxy the cookie stays with this service's own address)
            headers = [(b"location", b"./" + (b"?" + rest.encode() if rest else b"")),
                       (b"set-cookie", f"{self.cookie}={self.key}; HttpOnly; SameSite=Lax; Max-Age=2592000".encode()),
                       (b"referrer-policy", b"no-referrer"), (b"cache-control", b"no-store")]
            await send({"type": "http.response.start", "status": 303, "headers": headers})
            return await send({"type": "http.response.body", "body": b""})
        if self._has_cookie(scope):  # (some other "key=" in the query)
            return await self.app(scope, receive, send)
        api = scope["path"].startswith("/api/")
        await send({"type": "http.response.start", "status": 403, "headers": [
            (b"content-type", b"application/json" if api else b"text/plain; charset=utf-8"),
            (b"cache-control", b"no-store")]})
        await send({"type": "http.response.body", "body": (json.dumps(dict(detail=WHY)) if api else WHY).encode()})
