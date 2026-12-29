"""Does everything fit on the TV at its worst? Every kind of match, two to five a wave, all
judged, with names, games and rules as long as the app allows, on 16:9 and 16:10 screens.

Usage:  uv run python tools/check_tv_fits.py [path/to/chromium]
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from gamemaster import draw, library, night  # noqa: E402
from smoke import Browser, Server, free_port  # noqa: E402
from smoke_night import Party  # noqa: E402

WAVES = [["3v3", "2v2v2"], ["3v3", "2v2v2", "2v2"], ["3v3", "free-for-all", "2v2", "1v1"], ["2v2v2", "3v3", "2v2", "free-for-all", "1v1"]]
SIDES = {**draw.SIDES, "free-for-all": (1,) * 5}
NAME = "Wilhelmina W."                     # wide letters, and nearly night.PLAYER_NAME_MAX of them


def main() -> int:
    chromium = sys.argv[1] if len(sys.argv) > 1 else shutil.which("chromium")
    with tempfile.TemporaryDirectory(prefix="gm-fits-", ignore_cleanup_errors=True) as tmp:
        server = Server(free_port(), Path(tmp) / "data")
        server.start()
        browser = Browser(chromium, free_port(), Path(tmp))
        try:
            base = f"http://127.0.0.1:{server.port}"
            party, problems = Party(browser, base), []

            def tap(action, **args):
                urllib.request.urlopen(urllib.request.Request(f"{base}/api/night", json.dumps({"action": action, **args}).encode(),
                                                              {"Content-Type": "application/json"}))

            for i in range(24):
                tap("add_player", name=f"{NAME}{i:02}"[-night.PLAYER_NAME_MAX:])
            for action in ("captains", "drawn", "draft_rest", "start"):
                tap(action)
            for wave in WAVES:
                db = sqlite3.connect(server.data / "gamemaster.db")
                state = json.loads(db.execute("SELECT state FROM night").fetchone()[0])
                people = iter(range(24))
                game = {"name": "The Great Wobbling Tower Win"[:library.NAME_MAX], "rule": "Whoever builds the tallest one before the clock stops, wins"[:library.RULE_MAX],
                        "judged": True, "opens": "", "place": "Kitchen table", "bag": 12, "show": [], "secret": [], "seconds": 60, "makes": "", "play": [], "used": True}
                state["matches"] = [{"game": game, "kind": kind, "sides": [[next(people, 0) for _ in range(n)] for n in SIDES[kind]],
                                     "judges": [21, 22, 23], "votes": {}, "winner": None, "rerolled": False} for kind in wave]
                state.update(phase="ready", round=2, at=state["at"] + 1, crews=[[0, 1], list(range(12, 24))])
                db.execute("UPDATE night SET state = ?", (json.dumps(state),))
                db.commit()
                db.close()
                for width, height in ((1920, 1080), (1280, 800)):
                    browser.call("Emulation.setDeviceMetricsOverride", party.tv.session, width=width, height=height, deviceScaleFactor=1, mobile=False)
                    browser.call("Page.reload", party.tv.session)
                    party.tv.wait_text("Judges:")
                    time.sleep(0.5)
                    try:
                        party.fits()
                    except AssertionError as err:
                        problems.append(f"{width}x{height} {wave}: {str(err)[:200]}")
        finally:
            browser.close()
            server.stop()
    print("\n".join(problems) or f"Everything fits: {len(WAVES)} waves on two screen shapes.")
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
