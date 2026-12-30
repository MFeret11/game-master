"""The door for phones that come in over the internet (tunnel.py).

They never reach the app directly: everything passes through here first, and whatever isn't
named below is refused, so a new page or route stays private until it's added on purpose. It
takes the key in the code on the TV, and it opens the guests' pages only: never the tablet's,
the judge's or the TV's.
"""

from __future__ import annotations

import re
import secrets
from http.cookies import CookieError, SimpleCookie

from starlette.responses import PlainTextResponse, RedirectResponse, Response

COOKIE = "gm-guest"
COOKIE_SECONDS = 24 * 60 * 60
KEY = re.compile(r"/join/([\w-]+)")
ALIVE = "/alive"                         # for the tunnel to check that it's getting through
PAGES = {"me": "/me", "buzz": "/buzz", "survey-buzz": "/buzz?game=survey"}   # what a code can open
OPEN = {("GET", "/me"), ("GET", "/buzz"), ("POST", "/api/night/me"), ("POST", "/api/problem")}
BODY_MAX = 10_000                        # bytes: a name is a lot less
HEADERS = {"X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}


class FrontDoor:
    def __init__(self, app):
        self.app = app
        self.key = secrets.token_urlsafe(12)       # a new one every time Game Master starts

    def path(self, to: str) -> str:
        """What a code says after the address."""
        return f"/join/{self.key}?to={to}"

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] not in ("http", "websocket"):
            return
        # The tunnel runs on this machine, and the app trusts this machine (netinfo.on_console).
        # "outside" is for live.py.
        scope = {**scope, "client": ("the internet", 0), "outside": True}
        refusal = self._answer(scope)
        if refusal is None:
            await self.app(scope, receive, send)
        elif scope["type"] == "websocket":
            await receive()
            await send({"type": "websocket.close", "code": 1008})
        else:
            await refusal(scope, receive, send)

    def _answer(self, scope) -> Response | None:
        """What to say to this one, or None to let it in."""
        path = scope["path"]
        if scope["type"] == "http" and path == ALIVE:
            return PlainTextResponse("ok", headers=HEADERS)
        if scope["type"] == "http" and (tried := KEY.fullmatch(path)):
            return self._welcome(scope) if self._fits(tried[1]) else _no()
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        if not self._fits(_cookie(headers.get("cookie", ""))):
            return _no()
        if scope["type"] == "websocket":
            return None if path == "/ws" else _no()
        method = "GET" if scope["method"] == "HEAD" else scope["method"]
        if method == "GET" and path.startswith("/static/"):
            return None
        if (method, path) not in OPEN:
            return Response('{"error": "home_only", "message": "That only works on the home Wi-Fi."}', 403, HEADERS, "application/json")
        size = headers.get("content-length", "")
        if method == "POST" and not (size.isdecimal() and int(size) <= BODY_MAX):
            return PlainTextResponse("Too much.", 413, HEADERS)
        return None

    def _fits(self, key: str) -> bool:
        return secrets.compare_digest(key.encode(), self.key.encode())

    def _welcome(self, scope) -> Response:
        to = re.search(rb"(?:^|&)to=([\w-]+)", scope["query_string"])
        answer = RedirectResponse(PAGES.get(to[1].decode() if to else "", "/me"), 303, HEADERS)
        answer.set_cookie(COOKIE, self.key, COOKIE_SECONDS, secure=True, httponly=True, samesite="lax")
        return answer


def _cookie(header: str) -> str:
    try:
        found = SimpleCookie(header).get(COOKIE)
    except CookieError:
        return ""
    return found.value if found else ""


def _no() -> Response:
    return PlainTextResponse("Scan the code on the TV to join.", 403, HEADERS)
