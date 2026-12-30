"""Getting on, or out, with only a controller: the night's menu on the TV, and an unfinished night:

    uv run python tools/smoke_menu.py [--shots folder]
"""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

from smoke import Page, app_and_browser, ok, options, wait_for

A, B, START, DOWN = 0, 1, 9, 13


def play(base: str, browser, shots: Path | None) -> None:
    def act(action: str, **args) -> None:
        urllib.request.urlopen(urllib.request.Request(f"{base}/api/night", json.dumps({"action": action, **args}).encode(), {"Content-Type": "application/json"}))

    def open_tv() -> Page:
        """As the console does: a browser that has never seen this night."""
        page = Page(browser, f"{base}/tv", 1600, 900, mobile=False, fake_pads=1)
        page.js("window.__addPad(0)")
        page.wait_text("Gamemaster" if first else "unfinished night")
        return page

    first = True
    tv = open_tv()
    tv.wait_text("Who's here")
    for name in ("Sam", "Jordan", "Alex", "Casey"):
        act("add_player", name=name)
    for action, args in (("plan", {}), ("deal_teams", {}), ("drawn", {}), ("start", {}), ("choose_group", {"name": "Household Quarrel"}), ("open", {})):
        act(action, **args)
    tv.wait_text("Judge: scan this", timeout=25)
    tv.close()

    first = False
    tv = open_tv()
    tv.wait_text("round 1 of 10, 4 people")
    if shots:
        (shots / "menu-unfinished.png").write_bytes(tv.picture())
    tv.js(f"void window.__press(0, {A})")                 # not waiting: the page goes to the game at once
    tv.wait_text("Judge: scan this", timeout=25)
    tv.close()
    ok("an unfinished night: the TV asked first, and A carried on where it was")

    tv = open_tv()
    tv.press(0, DOWN)
    tv.press(0, A)
    tv.wait_text("Who's here", "Nobody yet")
    ok("or started a new one, instead of being stuck in the old one's game")

    act("add_player", name="Riley")
    tv.wait_text("Riley")
    tv.press(0, START)
    tv.wait_text("Carry on", "Undo a new player", "Start a new night")
    if shots:
        (shots / "menu-start.png").write_bytes(tv.picture())
    tv.press(0, B)
    wait_for(lambda: "Carry on" not in tv.text(), "the menu to close")
    tv.reload()
    tv.js("window.__addPad(0)")
    tv.wait_text("Riley")
    assert "unfinished" not in tv.text(), "a reload asked again"
    tv.press(0, START)
    tv.wait_text("Undo a new player")
    tv.press(0, DOWN)
    tv.press(0, A)
    tv.wait_text("Nobody yet")
    assert not tv.errors(), tv.errors()
    ok("Start opens the menu, B closes it, and Undo works from it")


def main() -> int:
    shots, chromium = options(sys.argv[1:])
    with app_and_browser(chromium) as (server, browser):
        play(server.base, browser, shots)
    print("\nAll good.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
