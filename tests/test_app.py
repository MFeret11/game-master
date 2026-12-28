"""End-to-end through HTTP and real WebSocket connections (SPEC §5.1)."""

import asyncio
import pytest
from fastapi.testclient import TestClient

from gamemaster import app as app_module
from gamemaster.app import create_app
from gamemaster.netinfo import lan_ip


def make_client(data_dir):
    return TestClient(create_app(data_dir=data_dir, port=8765))


@pytest.fixture
def client(tmp_path):
    with make_client(tmp_path) as c:
        yield c


def code(client):
    return client.get("/api/info").json()["room_code"]


def join(client, name):
    res = client.post("/api/join", json={"name": name, "code": code(client)})
    assert res.status_code == 200, res.text
    return res.json()


def read_until(ws, kind):
    while True:
        msg = ws.receive_json()
        if msg["type"] == kind:
            return msg


def test_pages_and_qr_are_served(client):
    assert "Game Master" in client.get("/tv").text
    assert client.get("/").status_code == 200
    qr = client.get("/qr.svg")
    assert qr.headers["content-type"].startswith("image/svg+xml")
    # Browsers only draw an SVG <img> that declares the SVG namespace.
    assert 'xmlns="http://www.w3.org/2000/svg"' in qr.text
    assert client.get("/static/live.js").status_code == 200


def test_join_needs_the_room_code(client):
    res = client.post("/api/join", json={"name": "Sam", "code": "ZZZZ"})
    assert res.status_code == 400 and res.json()["error"] == "bad_code"


def test_tv_sees_players_join_live(client):
    with client.websocket_connect("/ws") as tv:
        assert read_until(tv, "hello")["you"] is None
        assert read_until(tv, "state")["state"]["players"] == []
        join(client, "Sam")
        state = read_until(tv, "state")["state"]
        assert [p["name"] for p in state["players"]] == ["Sam"]
        assert state["events"][0]["text"] == "Sam joined"


def test_refresh_reconnects_as_the_same_player(client):
    me = join(client, "Jordan")
    for _ in range(3):  # three refreshes
        with client.websocket_connect(f"/ws?token={me['token']}") as phone:
            assert read_until(phone, "hello")["you"] == me["player_id"]


def test_two_tabs_with_the_same_token_both_work(client):
    me = join(client, "Casey")
    with client.websocket_connect(f"/ws?token={me['token']}") as a, \
         client.websocket_connect(f"/ws?token={me['token']}") as b:
        assert read_until(a, "hello")["you"] == read_until(b, "hello")["you"] == me["player_id"]


def test_unknown_token_is_told_to_join_again(client):
    with client.websocket_connect("/ws?token=not-a-real-token") as phone:
        assert phone.receive_json()["type"] == "unknown_token"
        assert read_until(phone, "hello")["you"] is None


def test_name_taken_offers_rejoin(client):
    first = join(client, "Riley")
    res = client.post("/api/join", json={"name": "riley", "code": code(client)})
    assert res.status_code == 409
    assert res.json()["error"] == "name_taken" and res.json()["player_id"] == first["player_id"]


def test_rejoin_signs_out_the_old_phone(client):
    me = join(client, "Taylor")
    with client.websocket_connect(f"/ws?token={me['token']}") as old_phone:
        read_until(old_phone, "state")
        res = client.post("/api/rejoin", json={"player_id": me["player_id"], "code": code(client)})
        assert res.status_code == 200
        assert read_until(old_phone, "signed_out")
    new_token = res.json()["token"]
    with client.websocket_connect(f"/ws?token={new_token}") as new_phone:
        assert read_until(new_phone, "hello")["you"] == me["player_id"]


def test_ping_gets_pong_and_sync_gets_state(client):
    with client.websocket_connect("/ws") as ws:
        read_until(ws, "phones")   # the last message sent on connect
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"
        ws.send_json({"type": "sync"})
        assert ws.receive_json()["type"] == "state"


def test_laptop_restart_keeps_everyone(tmp_path):
    with make_client(tmp_path) as before:
        room = code(before)
        me = join(before, "Morgan")
        join(before, "Drew")

    with make_client(tmp_path) as after:  # same data folder, new server
        assert code(after) == room
        with after.websocket_connect(f"/ws?token={me['token']}") as phone:
            assert read_until(phone, "hello")["you"] == me["player_id"]
            names = [p["name"] for p in read_until(phone, "state")["state"]["players"]]
            assert names == ["Morgan", "Drew"]


def test_starter_games_are_loaded_on_first_start(client):
    with client.websocket_connect("/ws") as ws:
        assert read_until(ws, "state")["state"]["library_size"] >= 10


def test_quit_only_works_on_the_machine_itself(tmp_path, monkeypatch):
    flag = tmp_path / "quit.flag"
    # Without a launcher (the Mac), there's no quit at all.
    with TestClient(create_app(data_dir=tmp_path, port=8765), client=("127.0.0.1", 5000)) as c:
        assert c.get("/api/info").json()["can_quit"] is False
        assert c.post("/api/quit").status_code == 403
    monkeypatch.setenv("GM_QUIT_FILE", str(flag))
    # A phone on the Wi-Fi can't quit.
    with TestClient(create_app(data_dir=tmp_path, port=8765), client=("192.168.1.50", 5000)) as phone:
        assert phone.get("/api/info").json()["can_quit"] is False
        assert phone.post("/api/quit").status_code == 403
    assert not flag.exists()
    # The TV on the console can.
    with TestClient(create_app(data_dir=tmp_path, port=8765), client=("127.0.0.1", 5000)) as tv:
        assert tv.get("/api/info").json()["can_quit"] is True
        assert tv.post("/api/quit").status_code == 200
    assert flag.exists()


def test_endpoints_that_read_the_database_run_on_the_event_loop(tmp_path):
    """A plain `def` endpoint runs on a worker thread, alongside actions on the same
    SQLite connection, and can read half a transaction (once that started a second
    party mid-game). Only endpoints that never touch the database may be plain."""
    import inspect

    plain_ok = {"/", "/tv", "/judge", "/card", "/buzz", "/api/quit", "/api/peril/clues",
                "/api/roulette", "/api/roulette/image/{category}",
                "/api/roulette/image/{category}/{game}", "/api/roulette/image/{category}/{game}/{version}",
                "/api/roulette/box/{category}/{game}", "/api/roulette/box/{category}/{game}/{version}",
                "/api/roulette/logo/{system}", "/api/roulette/play", "/api/roulette/reset"}   # roulette: files only
    app = create_app(data_dir=tmp_path, port=8765)
    for route in app.routes:
        endpoint = getattr(route, "endpoint", None)
        if endpoint and getattr(route, "path", "") not in plain_ok and not route.path.startswith("/static"):
            assert inspect.iscoroutinefunction(endpoint), f"{route.path} should be async def"


def test_static_files_are_rechecked_after_updates(client):
    res = client.get("/static/styles.css")
    assert res.headers["cache-control"] == "no-cache"
    again = client.get("/static/styles.css", headers={"If-None-Match": res.headers["etag"]})
    assert again.status_code == 304


def test_pages_ask_for_this_versions_styles_and_scripts(client):
    html = client.get("/judge").text
    assert '/static/styles.css?v=' in html and '/static/judge.js?v=' in html


def test_phone_buzzers_show_up_on_their_team(client):
    with client.websocket_connect("/ws") as tv, client.websocket_connect("/ws") as phone:
        assert read_until(tv, "phones")["survey"] == {}
        phone.send_json({"type": "buzzer", "game": "survey", "team": 2})
        assert read_until(tv, "phones")["survey"] == {"2": 1}
        phone.send_json({"type": "buzzer", "game": "survey", "team": None})   # switching teams
        assert read_until(tv, "phones")["survey"] == {}
        phone.send_json({"type": "buzzer", "game": "peril", "team": 1})
        assert read_until(tv, "phones")["peril"] == {"1": 1}
    with client.websocket_connect("/ws") as tv:
        assert read_until(tv, "phones")["peril"] == {}   # the phone left


def test_change_judge_lets_the_old_phone_go_until_a_new_one_scans(client):
    with client.websocket_connect("/ws") as tv, client.websocket_connect("/ws") as old:
        read_until(tv, "phones")
        old.send_json({"type": "judge"})
        assert read_until(tv, "phones")["judges"] == 1
        tv.send_json({"type": "change_judge"})
        now = read_until(tv, "phones")
        assert now["judges"] == 0 and now["changing_judge"]
        assert read_until(old, "judge_changed")
        with client.websocket_connect("/ws") as new:
            new.send_json({"type": "judge"})
            while (now := read_until(tv, "phones"))["judges"] == 0:
                pass
            assert now["judges"] == 1 and not now["changing_judge"]


def test_a_phone_that_vanished_does_not_hold_up_the_others(monkeypatch):
    """A phone that left the Wi-Fi stops taking messages: the TV still gets them, and it is let go."""
    monkeypatch.setattr(app_module, "SEND_SECONDS", 0.05)

    class Socket:
        def __init__(self, gone=False):
            self.gone, self.got, self.closed = gone, [], False

        async def send_text(self, text):
            if self.gone:
                await asyncio.sleep(60)
            self.got.append(text)

        async def close(self, code):
            self.closed = True

    async def run():
        hub, tv, phone = app_module.Hub(), Socket(), Socket(gone=True)
        hub.screens = {app_module.Screen(tv), app_module.Screen(phone)}
        await asyncio.wait_for(hub.broadcast({"type": "state"}), 5)
        await asyncio.sleep(0.05)
        assert len(tv.got) == 1 and phone.closed
        assert [s.ws for s in hub.screens] == [tv]

    asyncio.run(run())


def test_the_phones_address_on_a_network_that_uses_all_of_10(monkeypatch):
    """There 10.255.255.255 is the broadcast address, which the system refuses."""
    class Socket:
        def __init__(self, *_): pass
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def getsockname(self): return ("10.0.0.5", 1)
        def connect(self, to):
            if to[0] == "10.255.255.255":
                raise PermissionError

    monkeypatch.setattr("gamemaster.netinfo.socket.socket", Socket)
    assert lan_ip() == "10.0.0.5"
