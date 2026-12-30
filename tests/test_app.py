"""End-to-end through HTTP and real WebSocket connections (SPEC §5.1)."""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from gamemaster import live
from gamemaster import server
from gamemaster.app import create_app
from gamemaster.netinfo import lan_ip


def make_client(data_dir):
    return TestClient(create_app(data_dir=data_dir, port=8765))


@pytest.fixture
def client(tmp_path):
    with make_client(tmp_path) as c:
        yield c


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
    assert client.get("/static/shared/live.js").status_code == 200


def test_every_page_is_told_which_version_it_talks_to(client):
    with client.websocket_connect("/ws") as ws:
        hello = read_until(ws, "hello")
    assert f"?v={hello['app']}" in client.get("/judge").text


def test_ping_gets_pong_and_sync_gets_state(client):
    with client.websocket_connect("/ws") as ws:
        read_until(ws, "phones")   # the last message sent on connect
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"
        ws.send_json({"type": "sync"})
        assert ws.receive_json()["type"] == "state"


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

    plain_ok = {"/", "/me", "/api/night/song", "/judge", "/card", "/buzz", "/api/quit", "/api/peril/clues",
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
    res = client.get("/static/shared/base.css")
    assert res.headers["cache-control"] == "no-cache"
    again = client.get("/static/shared/base.css", headers={"If-None-Match": res.headers["etag"]})
    assert again.status_code == 304


def test_pages_ask_for_this_versions_styles_and_scripts(client):
    html = client.get("/judge").text
    assert '/static/shared/base.css?v=' in html and '/static/judge/judge.js?v=' in html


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
    monkeypatch.setattr(live, "SEND_SECONDS", 0.05)

    class Socket:
        def __init__(self, gone=False):
            self.gone, self.got, self.closed = gone, [], False

        async def send_text(self, text):
            if self.gone:
                await asyncio.sleep(60)
            self.got.append(text)

        async def close(self, code):
            self.closed = True

    noted = []

    async def run():
        hub, tv, phone = live.Hub(SimpleNamespace(note=lambda *what: noted.append(what))), Socket(), Socket(gone=True)
        hub.screens = {live.Screen(tv, "/tv"), live.Screen(phone, "/buzz")}
        await asyncio.wait_for(hub.broadcast({"type": "state"}), 5)
        await asyncio.sleep(0.05)
        assert len(tv.got) == 1 and phone.closed
        assert [s.ws for s in hub.screens] == [tv]
        assert [what for what, _ in noted] == ["/buzz stopped taking messages, let go"]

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


# The night ------------------------------------------------------------------------------


def tap(client, action, status=200, **args):
    res = client.post("/api/night", json={"action": action, **args})
    assert res.status_code == status, res.text
    return res.json()


def state(client):
    with client.websocket_connect("/ws") as ws:
        return read_until(ws, "state")["state"]


def to_group_game(client, name, teams=2):
    client.get("/tv")
    for i in range(12):
        tap(client, "add_player", name=f"Player {i}")
    tap(client, "plan")
    tap(client, "count_teams", count=teams)
    for action in ("captains", "drawn", "draft_rest"):
        tap(client, action)
    tap(client, "name_team", team=0, name="The Herons")
    tap(client, "start")
    tap(client, "choose_group", name=name)


def test_the_tv_starts_a_night_and_every_screen_sees_a_tap(client):
    assert state(client)["night"] is None
    client.get("/tv")
    with client.websocket_connect("/ws") as phone:
        assert read_until(phone, "state")["state"]["night"]["phase"] == "lobby"
        tap(client, "add_player", name="Sam")
        now = read_until(phone, "state")["state"]
        assert [p["name"] for p in now["night"]["players"]] == ["Sam"] and now["on_tv"] == "night"
    client.get("/tv")                                    # a refresh doesn't start another
    assert len(state(client)["night"]["players"]) == 1


def my_phone(client, action, status=200, **args):
    res = client.post("/api/night/me", json={"action": action, **args})
    assert res.status_code == status, res.text
    return res.json()


def test_a_phone_keeps_its_player_when_the_list_changes(client):
    assert my_phone(client, "join", 409, name="Sam")["error"] == "no_night"
    client.get("/tv")
    tap(client, "add_player", name="Jordan")
    sam = my_phone(client, "join", name="Sam")["id"]
    assert "already here" in my_phone(client, "join", 409, name="sam")["message"]
    tap(client, "remove_player", player=0)                 # Sam is first in the list now
    tap(client, "add_player", name="Alex")
    my_phone(client, "rename", id=sam, name="Sammy")
    my_phone(client, "home", id=sam)
    my_phone(client, "home", id=sam)                       # tapped twice: still home
    my_phone(client, "skip", id=sam)
    players = {p["name"]: p for p in state(client)["night"]["players"]}
    assert set(players) == {"Sammy", "Alex"} and players["Sammy"]["id"] == sam
    assert players["Sammy"]["home"] and players["Sammy"]["skip"] and not players["Alex"]["home"]
    my_phone(client, "home", id=sam, on=False)
    assert not state(client)["night"]["players"][0]["home"]


def test_a_phone_can_only_speak_for_its_own_player(client):
    client.get("/tv")
    assert my_phone(client, "skip", 409, id="someone")["error"] == "no_player"
    assert client.post("/api/night/me", json={"action": "undo"}).status_code == 422
    assert client.post("/api/night/me", json={"action": "plan"}).status_code == 422


def test_guests_scan_their_own_page_not_the_tablets(client):
    assert client.get("/api/info").json()["join_url"].endswith("/me")
    assert "/static/night/me.js" in client.get("/me").text


def test_a_stale_tap_is_refused_with_words_a_phone_can_show(client):
    client.get("/tv")
    assert tap(client, "add_player", 409, name="")["message"] == "Type your name first."
    assert tap(client, "plan", 409, at=99)["error"] == "moved_on"


def test_the_night_survives_a_restart(tmp_path):
    with make_client(tmp_path) as before:
        to_group_game(before, "Charades")
    with make_client(tmp_path) as after:
        now = state(after)["night"]
        assert now["phase"] == "group_play" and now["teams"][0] == "The Herons" and now["undo"]


def test_household_quarrel_opens_with_the_nights_teams_and_reports_the_winner(client):
    to_group_game(client, "Household Quarrel")
    assert state(client)["night"]["opened"] is None
    tap(client, "open")
    now = state(client)
    assert [t["name"] for t in now["survey"]["teams"]] == ["The Herons", "Red"]
    assert now["night"]["opened"] == {"game": "survey", "label": "Household Quarrel", "over": False, "winners": []}
    client.get("/survey")
    client.post("/api/survey", json={"action": "start"})
    client.post("/api/survey", json={"action": "fix_score", "team": 2, "amount": 50})
    client.app.state.server.conn.execute("UPDATE survey_game SET status = 'done'")
    opened = state(client)["night"]["opened"]
    assert opened["over"] and opened["winners"] == [1]
    tap(client, "side_won", side=1)
    now = state(client)["night"]
    assert now["phase"] == "rest" and now["opened"] is None
    assert {p["team"] for p in now["players"] if p["points"]} == {1}


@pytest.mark.parametrize("teams", [3, 4])
def test_household_quarrel_with_more_teams_gets_two_sides(client, teams):
    to_group_game(client, "Household Quarrel", teams)
    sides = [side["name"] for side in state(client)["night"]["sides"]]
    tap(client, "open")
    assert [t["name"] for t in state(client)["survey"]["teams"]] == sides and len(sides) == 2


def test_only_our_own_games_open(client):
    to_group_game(client, "Charades")
    assert tap(client, "open", 409)["error"] == "not_ours"


def test_leaving_a_game_goes_back_without_a_winner(client):
    to_group_game(client, "Household Quarrel")
    tap(client, "open")
    tap(client, "close_game")
    now = state(client)["night"]
    assert now["phase"] == "group_play" and now["opened"] is None


def test_a_mistake_in_the_games_list_is_explained(tmp_path):
    with make_client(tmp_path) as c:
        c.get("/tv")
        (tmp_path / "games.yaml").write_text("- name: Duel\n  play: [5v5]\n")
        res = tap(c, "new", 409)
        assert res["error"] == "bad_games" and "Duel" in res["message"]
    with pytest.raises(ValueError, match="Duel"):          # at start, it stops the server
        create_app(data_dir=tmp_path, port=8765)


def test_the_song_is_the_groups_own_if_there_is_one(tmp_path):
    with make_client(tmp_path) as c:
        c.get("/tv")
        assert c.get("/api/night/song").status_code == 404 and state(c)["night"]["own_song"] is False
        (tmp_path / "song.mp3").write_bytes(b"ID3 not really")
        assert c.get("/api/night/song").headers["content-type"] == "audio/mpeg"
        assert state(c)["night"]["own_song"] and state(c)["night"]["song"] > 10


def test_a_judges_phone_votes_and_the_winner_waits_for_the_tv(tmp_path, monkeypatch):
    (tmp_path / "games.yaml").write_text(JUDGED)
    monkeypatch.setattr(server, "ALL_IN_SECONDS", 0.3)
    with TestClient(create_app(data_dir=tmp_path, port=8765)) as client:
        client.get("/tv")
        ids = [my_phone(client, "join", name=f"Player {i}")["id"] for i in range(8)]
        for action, args in (("plan", {}), ("cadence", {"name": "only"}), ("deal_teams", {}), ("drawn", {}), ("start", {}), ("roll", {}),
                             ("drawn", {}), ("names", {}), ("drawn", {}), ("clock", {})):
            tap(client, action, **args)
        now = state(client)["night"]
        i, m = next((i, m) for i, m in enumerate(now["matches"]) if m["panel"] and m["wave"] == 0)
        ballot = {"at": now["at"], "match": i, "side": 1}
        assert my_phone(client, "vote", 409, id=ids[m["sides"][0][0]], **ballot)["error"] == "not_judge"
        with client.websocket_connect("/ws") as tv:
            read_until(tv, "state")
            for count, judge in enumerate(m["judges"], start=1):
                my_phone(client, "vote", id=ids[judge], **ballot)
                seen = read_until(tv, "state")["state"]["night"]
                assert len(seen["matches"][i]["voted"]) == count and seen["matches"][i]["winner"] is None
                assert all(p["points"] in (0, None) for p in seen["players"]) and "won" not in str(seen["said"])
            told = read_until(tv, "state")["state"]["night"]           # nobody tapped anything
            assert told["matches"][i]["winner"] == 1 and "won" in told["said"]["text"]


JUDGED = """
- {name: Flip, rule: Flip it., group: true, opener: true}
- {name: Story, rule: Tell one., play: [1v1, 2v2], judged: true}
- {name: Dance, rule: Do one., play: [1v1, 2v2], judged: true}
- {name: Song, rule: Sing one., play: [1v1, 2v2], judged: true}
- {name: Poem, rule: Say one., play: [1v1, 2v2], judged: true}
- {name: Joke, rule: Tell two., play: [1v1, 2v2], judged: true}
- {name: Race, rule: Run., play: [1v1, 2v2]}
- {name: Toss, rule: Throw., play: [1v1, 2v2]}
- {name: Stack, rule: Pile., play: [1v1, 2v2]}
"""
