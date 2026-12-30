"""Judges voting on their own phones, and the TV announcing who won, in headless Chromium:

    uv run python tools/smoke_votes.py [--shots folder]
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from smoke import Server, find_chromium, free_port, ok, options, running, wait_for
from smoke_night import Party

GAMES = "- {name: Flip Cup, rule: Flip it., group: true, opener: true}\n" + "".join(
    f"- {{name: {name}, rule: Whoever does it best wins., play: [1v1, 2v2], judged: true}}\n"
    for name in ("Short Story", "Dance-off", "Movie Pitch", "Bad Poetry", "Long Toast", "Slow Jam"))
PEOPLE = ["Sam", "Jordan", "Alex", "Casey", "Morgan", "Taylor", "Riley", "Drew"]


def main() -> int:
    shots, chromium = options(sys.argv[1:])
    with tempfile.TemporaryDirectory(prefix="gm-", ignore_cleanup_errors=True) as tmp:
        (data := Path(tmp) / "data").mkdir()
        (data / "games.yaml").write_text(GAMES)
        server = Server(free_port(), data)
        with running(server, find_chromium(chromium), Path(tmp)) as browser:
            play(Party(browser, server.base, shots))
    print("\nAll good.")
    return 0


def play(p: Party) -> None:
    def act(action: str, path: str = "night", **args) -> dict:
        ask = urllib.request.Request(f"{p.base}/api/{path}", json.dumps({"action": action, **args}).encode(), {"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(ask))

    def be(player: int) -> None:
        """The phone is this player's now."""
        p.phone.js(f"localStorage.setItem('gm-my-id', '{ids[player]}')")
        p.phone.reload()
        p.phone.wait_text(PEOPLE[player], "You judge")

    ids = [act("join", "night/me", name=name)["id"] for name in PEOPLE]
    for action, args in (("plan", {}), ("cadence", {"name": "only"}), ("deal_teams", {}), ("drawn", {}), ("start", {}), ("roll", {}),
                         ("drawn", {}), ("names", {}), ("drawn", {})):
        act(action, **args)
    match, m = next((i, m) for i, m in enumerate(p.night()["matches"]) if m["panel"] and m["wave"] == 0)
    first, second, *others = m["judges"]
    be(first)
    p.phone.wait_text("You vote here when it's over")
    act("clock")
    p.phone.wait_text("Who won?")
    p.shoot("votes-1-ballot")
    p.phone_fits()
    p.phone.click("document.querySelector('.me-vote button')")
    p.phone.wait_text("Your vote:")
    p.phone.tap("Go back", exact=True)
    assert not p.night()["matches"][match]["voted"], "it voted without asking"
    p.phone.click("document.querySelector('.me-vote button')")
    p.phone.tap("Vote", exact=True)
    p.phone.wait_text(f"You voted. 1 of {len(m['judges'])}")
    p.tv.wait_text(f"1 of {len(m['judges'])} votes in")
    p.shoot("votes-2-one-in")
    p.fits()
    ok("a judge's phone asked first, then voted, and the TV counted it")

    act("spotlight", match=match)
    p.tv.wait_text("1 of")
    p.fits()
    for judge in others:
        act("vote", "night/me", id=ids[judge], at=p.night()["at"], match=match, side=0)
    be(second)
    p.phone.click("document.querySelector('.me-vote button')")
    p.phone.tap("Vote", exact=True)
    p.tv.wait_text("All votes are in", timeout=2.5)
    p.phone.wait_text("All votes are in. Watch the TV!", timeout=1)
    assert " won" not in p.tv.js("document.getElementById('flash').innerText") + p.phone.text(), "the winner was out before the TV said so"
    p.shoot("votes-3-all-in")
    wait_for(lambda: p.night()["matches"][match]["winner"] == 0, "the announcement")
    p.phone.wait_text("won.")
    time.sleep(0.5)
    p.shoot("votes-4-winner")
    p.fits()
    assert " won " in p.tv.js("document.getElementById('flash').innerText")
    p.tap("Games", exact=True)
    p.tap("How the judges voted", exact=True)
    p.tablet.wait_text("Only to settle an argument?")
    p.tap("Show the votes", exact=True)
    p.tablet.wait_text(*(f"{PEOPLE[judge]} voted for" for judge in m["judges"]))
    p.shoot("votes-5-lookup")
    p.tap("Hide the votes", exact=True)
    wait_for(lambda: "voted for" not in p.tablet.text(), "the votes to be hidden")
    for page in (p.tv, p.tablet, p.phone):
        assert not page.errors(), page.errors()
    ok("the TV said all votes were in, and only then who won")


if __name__ == "__main__":
    sys.exit(main())
