"""Browser smoke test for the night: a short party, tapped on a tablet, shown on a TV.

Opens the TV and two devices in headless Chromium, then plays a three-round night the way
people would: names, captains, the draft, a group game, a wave of challenges with a veto, a
stand-in, the spotlight and secret votes, Household Quarrel opened from the night and scored
by itself, breaks, the final. The TV is reloaded mid-draw. Fails on any JavaScript error.

Usage:  uv run python tools/smoke_night.py [--shots folder] [path/to/chromium]
Not part of `pytest` (it needs Chromium).
"""

from __future__ import annotations

import base64
import json
import shutil
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from websockets.sync.client import connect

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke import Browser, Server, free_port, wait_for  # noqa: E402
from smoke_survey import Page  # noqa: E402

NAMES = ["Sam", "Jordan", "Alex", "Casey", "Morgan", "Taylor", "Riley", "Drew", "Quinn", "Avery", "Jamie", "Robin", "Kerry", "Alexandra"]
SHOTS: Path | None = None


def ok(text):
    print(f"ok  {text}")


class Party:
    def __init__(self, browser: Browser, base: str):
        self.b, self.base = browser, base
        self.tv = Page(browser, f"{base}/tv", 1600, 900, mobile=False)
        self.tv.wait_text("Who's here")
        self.tablet = Page(browser, f"{base}/", 810, 1080, mobile=True)
        self.phone = Page(browser, f"{base}/", 390, 844, mobile=True)

    def night(self) -> dict:
        with connect(self.base.replace("http", "ws") + "/ws") as ws:
            while (msg := json.loads(ws.recv()))["type"] != "state":
                pass
        return msg["state"]["night"]

    def phase(self, name: str, timeout: float = 45) -> dict:
        wait_for(lambda: self.night()["phase"] == name, f"the night to reach {name}", timeout)
        time.sleep(0.5)                                # the tablet takes no taps right after a step
        return self.night()

    def tap(self, label: str, page: Page | None = None, **kw) -> None:
        (page or self.tablet).tap(label, **kw)

    def shoot(self, name: str) -> None:
        if not SHOTS:
            return
        time.sleep(0.4)
        for page, who in ((self.tv, "tv"), (self.tablet, "tablet"), (self.phone, "phone")):
            data = self.b.call("Page.captureScreenshot", page.session, format="png")["data"]
            (SHOTS / f"{name}-{who}.png").write_bytes(base64.b64decode(data))

    def fits(self) -> None:
        """Nothing on the TV is cut off."""
        cut = self.tv.js("[...document.querySelectorAll('.nt, .nt-row, .nt-game, .nt-who, .nt-slot, .nt-team, .nt-big, .nt-scores')]"
                         ".filter((e) => e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1)"
                         ".map((e) => e.className + ': ' + e.innerText.slice(0, 40)).join(' | ')")
        assert not cut, f"cut off on the TV: {cut}"

    def settle(self) -> int:
        """Every match gets a winner: a tap, or three votes. Returns how many votes were cast."""
        votes = 0
        for i in range(len(self.night()["matches"])):
            while (m := self.night()["matches"][i])["winner"] is None:
                people = self.night()["players"]
                waiting = [j for j in m["judges"] if j not in m["voted"]]
                row = f"document.querySelectorAll('.rm-match')[{i}]"
                if waiting:
                    who, seen = people[waiting[0]]["name"], len(m["voted"])
                    self.tablet.js(f"[...{row}.querySelectorAll('.rm-pick button')].find((b) => b.innerText === '{who}').click()")
                    self.tablet.wait_text(f"{who}, who won?")
                    self.tablet.js("document.querySelector('.rm-pick button').click()")
                    wait_for(lambda: len(self.night()["matches"][i]["voted"]) > seen or self.night()["matches"][i]["winner"] is not None, "the vote")
                    votes += 1
                else:
                    self.tablet.js(f"{row}.querySelector('.rm-pick button').click()")
                    wait_for(lambda: self.night()["matches"][i]["winner"] is not None, "a winner")
                time.sleep(0.15)
        return votes


def play(p: Party) -> None:
    for name in NAMES[:-1]:
        p.tablet.js(f"document.getElementById('newname').value = '{name}'")
        p.tap("Add", exact=True)
        wait_for(lambda: name in [x["name"] for x in p.night()["players"]], f"{name} to be added")
    p.phone.js(f"document.getElementById('newname').value = '{NAMES[-1]}'")
    p.tap("Add", p.phone, exact=True)
    p.tv.wait_text(NAMES[-1], f"{len(NAMES)} here")
    p.tap("Add", exact=True)
    p.tablet.wait_text("Type your name first.")
    p.shoot("1-lobby")
    p.fits()
    ok("names from the tablet and a phone; an empty one is refused with words")

    p.tap("3", exact=True)
    p.tap("Jordan", exact=True)                           # a captain by hand, the others drawn
    p.tap("Draw the other captains")
    p.tablet.wait_text("Eyes on the TV")
    p.phase("draft")
    p.tv.wait_text("The draft", "Jordan captain")
    p.tablet.js("document.querySelector('.rm-pick button').click()")
    time.sleep(0.5)
    p.shoot("2-draft")
    p.tap("Deal the rest")
    p.phase("teams")
    p.tablet.js("(() => { const e = document.getElementById('team0'); e.focus(); e.value = 'The Herons'; e.dispatchEvent(new Event('change')); })()")
    p.tv.wait_text("Teams are set", "The Herons")
    p.shoot("3-teams")
    p.fits()
    for _ in range(7):
        before = p.night()["rounds"]
        p.tap("−", exact=True)
        wait_for(lambda: p.night()["rounds"] == before - 1, "a round less")
    ok("three teams: one captain by hand, two drawn on the TV; the draft; a team's name; three rounds")

    p.tap("Start the night")
    p.phase("call")
    p.tv.wait_text("come roll")
    p.shoot("4-roll")
    p.tap("Roll", exact=True)
    p.phase("group_play")
    p.tv.wait_text("Flip Cup", "Scores")
    p.shoot("5-group")
    p.fits()
    p.tap("The Herons")
    p.phase("rest")
    assert p.tv.js("document.getElementById('flash').innerText") == "The Herons won Flip Cup"
    p.shoot("6-break")
    p.fits()
    ok("the opener was drawn, the winner tapped, its whole team scored, and the break began")

    p.tap("Call everyone back")
    p.tv.wait_text("Come sit down")
    p.shoot("7-song")
    p.phase("call", 20)                                   # nobody taps anything: the TV ends the break
    ok("the song played and the next round started by itself")

    p.tap("Roll", exact=True)
    time.sleep(2)
    p.b.call("Page.reload", p.tv.session)                 # someone trips over the cable mid-draw
    p.phase("veto")
    p.tv.wait_text("Anything we hate?")
    ok("the TV was reloaded in the middle of a draw, and finished it")
    vetoed = p.night()["matches"][0]["game"]["name"]
    p.tap("Throw it out")
    wait_for(lambda: p.night()["vetoed"], "the veto")
    assert p.night()["matches"][0]["game"]["name"] != vetoed
    p.tablet.wait_text("Veto used")
    time.sleep(2.6)
    p.shoot("8-games")
    p.tap("Bring out the names")
    p.tablet.wait_text("Eyes on the TV")
    time.sleep(4)
    p.shoot("9-names")
    p.phase("ready", 60)
    p.shoot("10-ready")
    p.fits()
    gone = p.night()["matches"][0]["sides"][0][0]
    p.tap("Someone's missing")
    p.tablet.wait_text("Who's missing?")
    p.tap(p.night()["players"][gone]["name"], exact=True)
    try:
        wait_for(lambda: gone not in [x for m in p.night()["matches"] for s in m["sides"] for x in s], "the stand-in")
    except AssertionError as err:
        raise AssertionError(f"{err}; the tablet says: {p.tablet.text()[:300]!r}") from None
    time.sleep(2.4)
    ok("a veto, the names dealt, and a stand-in for someone missing")

    p.tap("Start the clock")
    p.phase("play")
    p.tap("Give it the TV")
    wait_for(lambda: p.night()["spot"], "the spotlight")
    p.shoot("11-spotlight")
    p.fits()
    p.tap("Back to the board")
    wait_for(lambda: not p.night()["spot"], "the board")
    votes = p.settle()
    p.tv.wait_text(f"{len(p.night()['matches'])} of {len(p.night()['matches'])} done")
    p.shoot("12-done")
    p.fits()
    assert "votes" not in json.dumps(p.night())
    p.tap("On to the second wave")
    p.phase("call")
    p.tap("Roll", exact=True)
    p.tap("Skip to the result")
    p.phase("veto")
    p.tap("Bring out the names")
    time.sleep(0.6)
    p.tap("Skip to the result")
    p.phase("ready")
    p.fits()
    p.tap("Start the clock")
    p.phase("play")
    votes += p.settle()
    p.tap("Take a break")
    p.phase("rest")
    p.tablet.wait_text("Undo the end of the wave")
    p.tap("Undo the end of the wave")
    p.phase("play")
    p.tap("Take a break")
    p.phase("rest")
    ok(f"two waves settled ({votes} secret votes), draws skipped, and an undo")

    p.tap("Call everyone back")
    p.phase("call", 20)
    p.tap("We know what we're playing")
    p.tap("Household Quarrel", exact=True)
    p.phase("group_play")
    p.tv.wait_text("This one needs two sides")
    p.shoot("13-two-sides")
    p.fits()
    p.tap("Open it on the TV")
    p.tv.wait_text("Judge: scan this", "This side", timeout=25)
    p.tablet.wait_text("Household Quarrel is on the TV")
    p.tap("Host it here") if p.tablet.js("[...document.querySelectorAll('button')].some((b) => b.innerText === 'Host it here')") \
        else p.tablet.js("document.querySelector('a.rm-go').click()")
    p.tablet.wait_text("Set up the game")
    p.shoot("14-quarrel")
    for body in ({"action": "start"}, {"action": "fix_score", "team": 2, "amount": 40}):
        call(p.base, "survey", body)
    call(p.base, "night", {"action": "close_game"})       # left halfway: both pages come back by themselves
    p.tv.wait_text("Household Quarrel", "Scores", timeout=20)
    p.tablet.wait_text("Open it on the TV", timeout=20)
    ok("Household Quarrel opened with the night's sides, hosted from the tablet, and both came back")
    side = p.night()["sides"][1]["players"]
    p.tap("That side")
    p.phase("rest")
    assert all(x["points"] is None for x in p.night()["players"])
    p.tv.wait_text("Hidden until the final")
    p.tap("Call everyone back")
    p.phase("awards", 20)
    p.tv.wait_text("Awards", "Best stand-in", "stood in", timeout=45)     # the last one: someone stood in earlier
    p.shoot("15-awards")
    p.fits()
    p.phase("final_pick", 60)
    p.shoot("16-final")
    p.fits()
    now = p.night()
    print(f"    {len(now['finalists'])} finalists")
    assert {now["players"][f]["team"] for f in now["finalists"]} == {0, 1, 2}
    p.tap("Draw for us")
    p.phase("final_play")
    champion = p.night()["finalists"][0]
    p.tap(p.night()["players"][champion]["name"], exact=True)
    p.phase("end")
    p.tv.wait_text("Game Master", p.night()["players"][champion]["name"])
    p.shoot("17-end")
    p.fits()
    assert sum(x["points"] for x in p.night()["players"]) > len(side)
    ok("scores hid for the end, the awards were handed out, the best of each team met in the final, and the TV crowned the winner")

    for page, who in ((p.tv, "TV"), (p.tablet, "tablet"), (p.phone, "phone")):
        assert not page.errors(), f"JavaScript errors on the {who}: {page.errors()}"


def call(base: str, what: str, body: dict) -> None:
    urllib.request.urlopen(urllib.request.Request(f"{base}/api/{what}", json.dumps(body).encode(), {"Content-Type": "application/json"}))


def main() -> int:
    global SHOTS
    args = sys.argv[1:]
    if "--shots" in args:
        i = args.index("--shots")
        SHOTS = Path(args[i + 1])
        SHOTS.mkdir(parents=True, exist_ok=True)
        del args[i:i + 2]
    chromium = args[0] if args else shutil.which("chromium") or shutil.which("google-chrome")
    if not chromium:
        print("Chromium not found.")
        return 1
    with tempfile.TemporaryDirectory(prefix="gm-night-", ignore_cleanup_errors=True) as tmp:
        server = Server(free_port(), Path(tmp) / "data")
        server.start()
        browser = Browser(chromium, free_port(), Path(tmp))
        try:
            play(Party(browser, f"http://127.0.0.1:{server.port}"))
        finally:
            browser.close()
            server.stop()
    print("\nAll good.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
