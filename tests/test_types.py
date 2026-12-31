"""static/shared/types.d.ts says what the server sends. Here real snapshots are held against it,
so the pages' type check (tools/check_types.py) can be believed."""

import re
from pathlib import Path

from fastapi.testclient import TestClient

from gamemaster.app import create_app
from test_peril import data_dir  # noqa: F401  (a folder with a few made-up clues)

SOURCE = re.sub(r"//.*", "", (Path(__file__).resolve().parent.parent / "static" / "shared" / "types.d.ts").read_text())
TYPES = {name: dict(re.findall(r"(\w+): ([^;]+);", body)) for name, body in re.findall(r"interface (\w+) \{(.*?)\}", SOURCE, re.S)}
PLAIN = {"string": str, "boolean": bool, "number": (int, float)}


def mismatch(value, declared: str, where: str) -> str | None:
    """Why this value isn't what the file says, or None."""
    declared = " ".join(declared.split()).strip("| ")
    options = declared.split(" | ")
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


def test_the_check_itself_notices():
    good = {"red": 1, "blue": 0}
    assert mismatch(good, "ShelfScore", "s") is None
    assert "null" in mismatch({**good, "red": None}, "ShelfScore", "s")
    assert "only the server" in mismatch({**good, "more": 1}, "ShelfScore", "s")
    assert "not a number" in mismatch({**good, "red": "1"}, "ShelfScore", "s")
    assert "'green'" in mismatch("green", '"red" | "blue"', "s")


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

        client.get("/shelf")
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
