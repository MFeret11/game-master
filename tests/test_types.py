"""static/shared/types.d.ts says what the server sends. Here real snapshots are held against it,
so the pages' type check (tools/check_types.py) can be believed."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from gamemaster.app import create_app
from test_night import Night
from test_peril import data_dir  # noqa: F401  (a folder with a few made-up clues)

SOURCE = re.sub(r"//.*", "", (Path(__file__).resolve().parent.parent / "static" / "shared" / "types.d.ts").read_text())
TYPES = {name: dict(re.findall(r"(\w+): ([^;]+);", body)) for name, body in re.findall(r"interface (\w+) \{(.*?)\}", SOURCE, re.S)}
ALIASES = {name: " ".join(what.split()) for name, what in re.findall(r"type (Side|Kind) = ([^;]+);", SOURCE)}
PLAIN = {"string": str, "boolean": bool, "number": (int, float)}


def mismatch(value, declared: str, where: str) -> str | None:
    """Why this value isn't what the file says, or None."""
    declared = " ".join(declared.split()).strip("| ")
    options = [ALIASES.get(o, o) for o in declared.split(" | ")]
    options = [o for option in options for o in option.split(" | ")]
    if value is None:
        return None if "null" in options else f"{where} can be null"
    options = [o for o in options if o != "null"]
    if isinstance(value, str) and options[0].startswith('"'):
        return None if f'"{value}"' in options else f"{where} can be {value!r}"
    kind = options[0]
    if kind.endswith("[]"):
        if not isinstance(value, list):
            return f"{where} isn't a list"
        return next(filter(None, (mismatch(v, kind[:-2], f"{where}[]") for v in value)), None)
    if kind.startswith("Record<string, "):
        return next(filter(None, (mismatch(v, kind[len("Record<string, "):-1], f"{where}.{key}") for key, v in value.items())), None)
    if kind in PLAIN:
        fits = isinstance(value, PLAIN[kind]) and (kind == "boolean" or not isinstance(value, bool))
        return None if fits else f"{where} is {value!r}, not a {kind}"
    fields = TYPES[kind]
    if set(value) != set(fields):
        return f"{where} ({kind}): only the server has {set(value) - set(fields)}, only the file has {set(fields) - set(value)}"
    return next(filter(None, (mismatch(value[f], fields[f], f"{where}.{f}") for f in fields)), None)


def check(value, kind):
    assert not (problem := mismatch(value, kind, kind)), problem


def test_the_check_itself_notices(tmp_path):
    good = {"n": 1, "text": "x"}
    assert mismatch(good, "Said", "s") is None
    assert "null" in mismatch({**good, "text": None}, "Said", "s")
    assert "only the server" in mismatch({**good, "more": 1}, "Said", "s")
    assert "not a number" in mismatch({**good, "n": "1"}, "Said", "s")
    assert "'5v5'" in mismatch("5v5", "Kind", "k")


@pytest.mark.parametrize("teams", [2, 3])
def test_the_night_is_what_the_pages_are_told(tmp_path, monkeypatch, teams):
    n = Night(tmp_path / "gm.db", teams=teams)
    seen, tap = set(), n.tap

    def tap_and_check(action, **args):
        tap(action, **args)
        view = n.view
        seen.add(view["phase"])
        check(view, "Night")

    monkeypatch.setattr(n, "tap", tap_and_check)
    n.to_plan()
    n.tap("deal_teams")
    n.tap("drawn")
    n.tap("undo")
    n.to_teams()
    n.tap("rounds", count=2)
    n.tap("start")
    n.play_group()
    n.end_break()
    n.to_round()
    while n.now["phase"] == "ready":
        i, m = n.on()[0]
        n.tap("stand_in", match=i, player=m["sides"][0][0])
        n.tap("clock")
        n.tap("spotlight", match=i)
        n.settle()
        n.tap("next_wave")
    n.end_break()
    while n.now["phase"] in ("awards", "finalists"):
        n.tap("drawn")
    n.tap("final_draw")
    n.tap("crown", player=n.now["finalists"][0])
    assert {"plan", "dealing", "draft", "group_play", "names", "play", "rest", "awards", "final_pick", "end"} <= seen


def state(client):
    with client.websocket_connect("/ws") as ws:
        while (msg := ws.receive_json())["type"] != "state":
            pass
    check(msg["state"], "State")
    return msg["state"]


def test_quarrel_and_peril_are_what_the_pages_are_told(data_dir):  # noqa: F811
    with TestClient(create_app(data_dir=data_dir, port=8765)) as client:
        def act(game, action, **args):
            res = client.post(f"/api/{game}", json={"action": action, **args})
            assert res.status_code == 200, res.text
            return state(client)[game]

        client.get("/tv")
        act("survey", "new")
        for action, args in (("start", {}), ("show_question", {}), ("buzz", {"team": 1}), ("reveal", {"rank": 2}), ("strike", {}),
                             ("control", {"team": 1}), ("strike", {}), ("strike", {}), ("strike", {}), ("strike", {}), ("next", {})):
            act("survey", action, **args)

        now = act("peril", "new")
        act("peril", "start")
        act("peril", "picker", team=1)
        doubles = {r[0] for r in client.app.state.server.conn.execute("SELECT id FROM peril_clue WHERE double_trouble = 1")}
        ids = [c["id"] for cat in now["categories"] for c in cat["clues"]]
        plain, double = next(i for i in ids if i not in doubles), next(iter(doubles))
        for action, args in (("open", {"clue_id": plain}), ("open_buzzers", {}), ("buzz", {"team": 2}), ("judge", {"right": False}),
                             ("buzz", {"team": 1}), ("judge", {"right": True}), ("board", {}), ("open", {"clue_id": double}),
                             ("dd_wager", {"team": 1, "wager": 5}), ("open_buzzers", {}), ("judge", {"right": True}), ("board", {}),
                             ("final", {}), ("final_clue", {}), ("final_reveal", {}), ("finish", {})):
            now = act("peril", action, **args)
        assert now["status"] == "done"
