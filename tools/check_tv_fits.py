"""Does everything fit on the TV at its worst? Every kind of match, two to six in each
half of a round, all judged, with names, games and rules as long as the app allows, on 16:9 and 16:10 screens.

Usage:  uv run python tools/check_tv_fits.py [--shots folder] [path/to/chromium]
"""

from __future__ import annotations

import itertools
import json
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from gamemaster.night import document, draw, games_list  # noqa: E402
from smoke import app_and_browser, options  # noqa: E402
from smoke_night import Party  # noqa: E402

# What one half of the round can look like, up to 12 or 13 people.
HALVES = [["3v3", "2v2v2"], ["3v3", "free-for-all", "2v2"], ["2v2", "2v2", "2v2"], ["1v1"] * 6]
SMALLEST_PX = 50           # a finalist's name on a 1080p TV, to be read from across the room
SIDES = {**draw.SIDES, "free-for-all": (1,) * 5}
NAME = "Wilhelmina W."                     # wide letters, and nearly document.PLAYER_NAME_MAX of them


def main() -> int:
    shots, chromium = options(sys.argv[1:])
    with app_and_browser(chromium) as (server, browser):
        base = server.base
        party, problems = Party(browser, base), []

        def tap(action, **args):
            urllib.request.urlopen(urllib.request.Request(f"{base}/api/night", json.dumps({"action": action, **args}).encode(),
                                                          {"Content-Type": "application/json"}))

        for i in range(24):
            tap("add_player", name=f"{NAME}{i:02}"[-document.PLAYER_NAME_MAX:])
        for action in ("plan", "captains", "drawn", "draft_rest", "start"):
            tap(action)
        for kinds, (phase, on) in itertools.product(HALVES, (("ready", 0), ("play", 0), ("ready", 1))):
            db = sqlite3.connect(server.data / "gamemaster.db")
            state = json.loads(db.execute("SELECT state FROM night").fetchone()[0])
            people = iter(range(24))
            game = {"name": "The Great Wobbling Tower Win"[:games_list.NAME_MAX], "rule": "Whoever builds the tallest one before the clock stops, wins"[:games_list.RULE_MAX],
                    "judged": True, "opens": "", "place": "Kitchen table", "bag": 12, "show": [], "secret": [], "seconds": 60, "makes": "", "play": [], "used": True}
            state["matches"] = [{"wave": half, "game": game, "kind": kind, "sides": [[next(people, 0) for _ in range(n)] for n in SIDES[kind]],
                                 "judges": [19, 20, 21, 22, 23], "votes": {}, "winner": 0 if half < on else None, "rerolled": False}
                                for half in (0, 1) for kind in kinds]
            state.update(phase=phase, round=2, at=state["at"] + 1, wave=on, until=time.time() + 300)
            db.execute("UPDATE night SET state = ?", (json.dumps(state),))
            db.commit()
            db.close()
            for width, height in ((1920, 1080), (1280, 800)):
                party.tv.resize(width, height)
                party.tv.reload()
                party.tv.wait_text("Judges")
                time.sleep(0.5)
                name = f"{width}-{phase}-{on}-{'-'.join(kinds)}"
                if shots:
                    (shots / f"{name}.png").write_bytes(party.tv.picture())
                try:
                    party.fits()
                except AssertionError as err:
                    problems.append(f"{name}: {str(err)[:200]}")
        for count, phase in itertools.product((2, 5, 8, 12), ("final_pick", "final_play")):      # ties for the final
            db = sqlite3.connect(server.data / "gamemaster.db")
            state = json.loads(db.execute("SELECT state FROM night").fetchone()[0])
            state.update(phase=phase, at=state["at"] + 1, finalists=list(range(count)), pick=game)
            db.execute("UPDATE night SET state = ?", (json.dumps(state),))
            db.commit()
            db.close()
            party.tv.resize(1920, 1080)
            party.tv.reload()
            party.tv.wait_text("The final")
            time.sleep(0.5)
            if shots:
                (shots / f"{phase}-{count}.png").write_bytes(party.tv.picture())
            smallest = party.tv.js("Math.min(...[...document.querySelectorAll('.nt-panel b')].map((e) => parseFloat(getComputedStyle(e).fontSize)))")
            if smallest < SMALLEST_PX:
                problems.append(f"{phase} with {count} finalists: a name is only {smallest:.0f} px high")
            try:
                party.fits()
            except AssertionError as err:
                problems.append(f"{phase} with {count} finalists: {str(err)[:200]}")
    print("\n".join(problems) or f"Everything fits: {len(HALVES)} kinds of round, before and after the halves swap, on two screen shapes.")
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
