"""Phones from the internet: what the front door lets in, and when the codes point to it."""

import asyncio
import stat
import sys

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from gamemaster import tunnel
from gamemaster.app import create_app
from gamemaster.front_door import COOKIE, OPEN, FrontDoor


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("GM_QUIT_FILE", str(tmp_path / "quit"))      # as on the console, where this machine is trusted
    with TestClient(create_app(data_dir=tmp_path, port=8765), client=("127.0.0.1", 1)) as client:
        client.get("/tv")
        yield client


@pytest.fixture
def door(home):
    return FrontDoor(home.app)


def visitor(door):
    return TestClient(door, base_url="https://party.example", client=("127.0.0.1", 1), follow_redirects=False)


def guest(door):
    phone = visitor(door)
    assert phone.get(door.path("me")).headers["location"] == "/me"
    return phone


def listen(phone):
    # The test client leaves a secure cookie out of its pretend ws:// address. A browser sends it, over wss.
    return phone.websocket_connect("/ws", headers={"cookie": f"{COOKIE}={phone.cookies[COOKIE]}"})


def test_without_the_code_nothing_opens(door):
    phone = visitor(door)
    for path in ("/", "/me", "/buzz", "/judge", "/tv", "/static/shared/live.js", "/api/info", "/qr.svg", "/join/", "/join/wrong"):
        assert phone.get(path).status_code == 403, path
    assert phone.post("/api/night/me", json={"action": "join", "name": "Sam"}).status_code == 403
    with pytest.raises(WebSocketDisconnect), phone.websocket_connect("/ws") as ws:
        ws.receive_json()
    phone.cookies.set(COOKIE, "wrong")
    assert phone.get("/me").status_code == 403


def test_the_code_opens_the_guests_pages(door, home):
    phone = guest(door)
    assert "/static/night/me.js" in phone.get("/me").text
    assert phone.get("/static/night/me.js").status_code == 200
    assert phone.post("/api/night/me", json={"action": "join", "name": "Sam"}).status_code == 200
    with listen(phone) as ws:
        while (message := ws.receive_json())["type"] != "state":
            pass
    assert [p["name"] for p in message["state"]["night"]["players"]] == ["Sam"]
    assert phone.get(door.path("survey-buzz")).headers["location"] == "/buzz?game=survey"
    assert phone.get(door.path("judge")).headers["location"] == "/me"
    cookie = visitor(door).get(door.path("me")).headers["set-cookie"].lower()
    assert "secure" in cookie and "httponly" in cookie and "samesite=lax" in cookie


def test_a_guest_can_reach_nothing_else(door, home, tmp_path):
    """Every route the app has, so a new one is private until someone opens it on purpose."""
    phone, tried = guest(door), 0
    for route in home.app.routes:
        for method in getattr(route, "methods", None) or ():
            if (method if method != "HEAD" else "GET", route.path) in OPEN:
                continue
            assert phone.request(method, route.path, json={"action": "undo"}).status_code == 403, f"{method} {route.path}"
            tried += 1
    assert tried > 20 and not (tmp_path / "quit").exists()
    for sneaky in ("/static/../api/info", "/static/%2e%2e/api/info", "//judge", "/me/../judge"):
        assert phone.get(sneaky).status_code in (403, 404), sneaky
    assert phone.post("/api/night/me", content=b"x" * 20_000).status_code == 413


def test_a_guest_cant_take_over_as_the_judge(door, home):
    with listen(guest(door)) as ws:
        for kind in ("judge", "change_judge", "music"):
            ws.send_json({"type": kind, "level": 0})
        ws.send_json({"type": "ping"})
        while ws.receive_json()["type"] != "pong":
            pass
        phones = home.app.state.server.hub.phones()
        assert phones["judges"] == 0 and not phones["changing_judge"]


def test_its_off_unless_asked_for(home):
    server = home.app.state.server
    assert server.tunnel is None and server.scan_url("me") == f"{server.base_url()}/me"
    info = home.get("/api/info").json()
    assert info["internet"] is False and info["codes"] == 0


FAKE = """#!{python}
import sys, time
for words in ("ERR failed to request https://api.trycloudflare.com/tunnel", "|  https://some-party-words.trycloudflare.com  |",
              "INF Registered tunnel connection connIndex=0"):
    print(words, file=sys.stderr, flush=True)
time.sleep(60)
"""


def test_the_codes_follow_the_tunnel(tmp_path, monkeypatch):
    fake = tmp_path / "cloudflared"
    fake.write_text(FAKE.format(python=sys.executable))
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("GM_INTERNET", "1")
    monkeypatch.setenv("GM_CLOUDFLARED", str(fake))
    monkeypatch.setattr(tunnel, "SETTLE_SECONDS", 0.02)
    monkeypatch.setattr(tunnel, "CHECK_SECONDS", 0.02)
    working = [False]
    monkeypatch.setattr(tunnel, "_gets_through", lambda url: working[0])
    app = create_app(data_dir=tmp_path, port=8765)
    server = app.state.server

    async def until(found):
        async with asyncio.timeout(10):
            while not found():
                await asyncio.sleep(0.01)

    async def night():
        async with server.running(app):
            await asyncio.sleep(0.5)
            assert server.tunnel.url is None                          # an address, but it doesn't work yet
            working[0] = True
            await until(lambda: server.tunnel.url)
            assert server.scan_url("buzz").startswith("https://some-party-words.trycloudflare.com/join/")
            assert server.scan_url("judge") == f"{server.base_url()}/judge"      # the judge runs the game: only at home
            working[0] = False
            await until(lambda: not server.tunnel.url)
            assert server.scan_url("buzz") == f"{server.base_url()}/buzz"
            program = server.tunnel._program
        assert program.returncode is not None                         # it stops with Game Master

    asyncio.run(night())


def test_without_cloudflared_the_night_goes_on(tmp_path, monkeypatch):
    monkeypatch.setenv("GM_INTERNET", "1")
    monkeypatch.setenv("GM_CLOUDFLARED", str(tmp_path / "missing"))
    with TestClient(create_app(data_dir=tmp_path, port=8765)) as client:
        assert client.get("/tv").status_code == 200 and client.get("/api/info").json()["internet"] is False
    assert "cloudflared isn't on this machine" in (tmp_path / "problems.log").read_text()
