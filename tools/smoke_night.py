"""Browser smoke test for the night: a short party, tapped on a tablet, shown on a TV.

Opens the TV and two devices in headless Chromium, then plays a three-round night the way
people would: names, captains, the draft, a group game, a wave of challenges with a veto, a
stand-in, the spotlight and secret votes, Household Quarrel opened from the night and scored
by itself, breaks, the final. The TV is reloaded mid-draw. Fails on any JavaScript error.

Usage:  uv run python tools/smoke_night.py [--shots folder] [path/to/chromium]
Not part of `pytest` (it needs Chromium).
"""

from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

from websockets.sync.client import connect

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke import Browser, Page, app_and_browser, ok, options, wait_for  # noqa: E402

NAMES = ["Sam", "Jordan", "Alex", "Casey", "Morgan", "Taylor", "Riley", "Drew", "Quinn", "Avery", "Jamie", "Robin", "Kerry", "Alexandra"]

class Party:
    def __init__(self, browser: Browser, base: str, shots: Path | None = None):
        self.b, self.base, self.shots = browser, base, shots
        self.tv = Page(browser, f"{base}/tv", 1600, 900, mobile=False)
        self.tv.wait_text("Who's here")
        self.tablet = Page(browser, f"{base}/", 810, 1080, mobile=True)
        self.phone = Page(browser, f"{base}/me", 390, 844, mobile=True)
        for page, box in ((self.tablet, "newname"), (self.phone, "myname")):      # nothing can be typed until they have opened
            wait_for(lambda: page.js(f"Boolean(document.getElementById('{box}'))"), "the box for a name")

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
        if not self.shots:
            return
        time.sleep(0.4)
        for page, who in ((self.tv, "tv"), (self.tablet, "tablet"), (self.phone, "phone")):
            (self.shots / f"{name}-{who}.png").write_bytes(page.picture())

    def fits(self) -> None:
        """Nothing on the TV is cut off."""
        cut = self.tv.js("[...document.querySelectorAll('.nt, .nt-column, .nt-column h2, .nt-cards, .nt-card, .nt-card header, .nt-card p, .nt-sides, .nt-slot, .nt-judges, .nt-plan, .nt-tiles div, .nt-team, .nt-team div, .nt-big, .nt-sign, .nt-panel, .nt-strip span, .nt-song, .nt-plate, .nt-names, .nt-scores')]"
                         ".filter((e) => e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1)"
                         ".map((e) => e.className + ': ' + e.innerText.slice(0, 40)).join(' | ')")
        assert not cut, f"cut off on the TV: {cut}"

    def phone_knows(self) -> None:
        """The guest's phone shows what they play and judge this round, and nobody else's matches."""
        me, now = len(NAMES) - 1, self.night()
        assert now["players"][me]["name"] == NAMES[-1]
        mine = [("You judge" if me in m["judges"] else "You play", m["game"]["name"])
                for m in sorted(now["matches"], key=lambda m: m["wave"]) if me in m["judges"] or any(me in s for s in m["sides"])]
        assert mine, "the guest has nothing to do this round"
        def shown():
            return self.phone.js("[...document.querySelectorAll('.me-card')].map((c) => [c.querySelector('header b').textContent, c.querySelector('h2').textContent])")
        wait_for(lambda: [tuple(c) for c in shown()] == mine, f"the phone to show {mine}, not {shown()}", 5)
        self.phone_fits()

    def phone_fits(self) -> None:
        cut = self.phone.js("[...document.querySelectorAll('.rm, .rm *')].filter((e) => e.scrollWidth > e.clientWidth + 1 && e.clientWidth).map((e) => e.className + ': ' + e.textContent.slice(0, 40)).join(' | ')")
        assert not cut, f"cut off on the phone: {cut}"

    def settle(self) -> int:
        """Every match gets a winner: a tap, or three votes. Returns how many votes were cast."""
        votes, wave = 0, self.night()["wave"]
        on = [i for i, m in enumerate(self.night()["matches"]) if m["wave"] == wave]
        for box, i in enumerate(on):
            while (m := self.night()["matches"][i])["winner"] is None:
                people = self.night()["players"]
                waiting = [j for j in m["judges"] if m["panel"] and j not in m["voted"]]
                row = f"document.querySelectorAll('.rm-match')[{box}]"
                if waiting:
                    who, seen = people[waiting[0]]["name"], len(m["voted"])
                    self.tablet.click(f"[...{row}.querySelectorAll('.rm-pick button')].find((b) => b.innerText === '{who}')")
                    self.tablet.wait_text(f"{who}, who won?")
                    self.tablet.click("document.querySelector('.rm-pick button')")
                    wait_for(lambda: len(self.night()["matches"][i]["voted"]) > seen or self.night()["matches"][i]["winner"] is not None, "the vote")
                    votes += 1
                elif m["panel"]:                       # "All votes are in": the winner comes by itself
                    wait_for(lambda: self.night()["matches"][i]["winner"] is not None or not self.night()["matches"][i]["panel"], "the announcement")
                else:
                    self.tablet.click(f"{row}.querySelector('.rm-pick button')")
                    wait_for(lambda: self.night()["matches"][i]["winner"] is not None, "a winner")
                time.sleep(0.15)
        return votes


def play(p: Party) -> None:
    for name in NAMES[:-1]:
        p.tablet.js(f"document.getElementById('newname').value = '{name}'")
        p.tap("Add", exact=True)
        wait_for(lambda: name in [x["name"] for x in p.night()["players"]], f"{name} to be added")
    p.phone.js(f"document.getElementById('myname').value = '{NAMES[-1]}'")
    p.tap("Join", p.phone, exact=True)
    p.phone.wait_text("You're in")
    p.phone.reload()
    p.phone.wait_text("You're in")                        # it remembers whose it is
    assert "That's everyone" not in p.phone.text() and "Undo" not in p.phone.text(), "a guest's phone can run the night"
    p.tv.wait_text(NAMES[-1], f"{len(NAMES)} here")
    p.tap("Add", exact=True)
    p.tablet.wait_text("Type your name first.")
    p.shoot("1-lobby")
    p.fits()
    ok("names from the tablet and a phone; an empty one is refused with words")

    p.tap("That's everyone")
    p.phase("plan")
    p.tv.wait_text("Tonight", "Every kind of match")
    p.shoot("1b-plan")
    p.fits()
    p.tap("Free-for-all")
    p.tv.wait_text("Only 1v1")
    p.tap("Free-for-all")
    p.tap("Only challenges")
    wait_for(lambda: not any(p.night()["plan"]), "a night of challenges")
    p.tap("Take turns")
    wait_for(lambda: p.night()["plan"][:4] == [True, False, True, False], "turns again")
    time.sleep(0.3)
    p.tablet.click("document.querySelectorAll('.rm-rounds button')[3]")
    wait_for(lambda: p.night()["plan"][:4] == [True, False, True, True], "one round to change")
    time.sleep(0.3)
    p.tablet.click("document.querySelectorAll('.rm-rounds button')[3]")
    p.tap("At random", exact=True)
    p.tap("Deal the teams")
    p.phase("teams")
    p.tv.wait_text("Teams are set")
    p.shoot("1c-dealt")
    p.tap("Undo the teams")
    p.phase("plan")
    p.tap("Captains pick", exact=True)
    ok("the plan: kinds of match, the order of the rounds, one round changed; teams at random, and an undo")

    p.tap("3", exact=True)
    p.tap("Jordan", exact=True)                           # a captain by hand, the others drawn
    p.tap("Draw the other captains")
    p.tablet.wait_text("Eyes on the TV")
    p.phase("draft")
    p.tv.wait_text("The draft", "Jordan")
    p.tablet.click("document.querySelector('.rm-pick button')")
    time.sleep(0.5)
    p.shoot("2-draft")
    p.fits()
    p.tap("Deal the rest")
    p.phase("teams")
    p.tablet.js("(() => { const e = document.getElementById('team0'); e.focus(); e.value = 'The Herons'; e.dispatchEvent(new Event('change')); })()")
    p.tv.wait_text("Teams are set", "The Herons")
    p.phone.wait_text("You're on")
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
    p.fits()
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
    p.fits()
    p.phase("call", 20)                                   # nobody taps anything: the TV ends the break
    ok("the song played and the next round started by itself")

    p.tap("Roll", exact=True)
    time.sleep(2)
    p.tv.reload()                 # someone trips over the cable mid-draw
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
    p.phone.wait_text("Eyes on the TV")                   # it has the names already, and must not tell
    assert not p.phone.js("document.querySelector('.me-card')"), "the phone gave the draw away"
    p.shoot("9-names")
    p.phase("ready", 60)
    p.phone_knows()
    p.shoot("10-ready")
    p.fits()
    gone = p.night()["matches"][0]["sides"][0][0]
    p.tap("Someone's missing")
    p.tablet.wait_text("Who's missing?")
    p.tap(p.night()["players"][gone]["name"], exact=True)
    wait_for(lambda: gone not in [x for m in p.night()["matches"] for s in m["sides"] for x in s], "the stand-in")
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
    on = sum(m["wave"] == 0 for m in p.night()["matches"])
    p.tv.wait_text(f"{on} of {on} done")
    p.shoot("12-done")
    p.fits()
    assert "votes" not in json.dumps(p.night())
    first = p.night()["matches"]
    p.tap("Trade places")
    p.phase("ready")
    p.tv.wait_text("Second half", "Trade places!")
    assert [m["sides"] for m in p.night()["matches"]] == [m["sides"] for m in first], "the second half was dealt again"
    p.phone_knows()
    p.shoot("12b-second-half")
    p.fits()
    p.tap("Start the clock")
    p.phase("play")
    votes += p.settle()
    p.tap("Take a break")
    p.phase("rest")
    p.tablet.wait_text("Undo the end of this half")
    p.tap("Undo the end of this half")
    p.phase("play")
    p.tap("Take a break")
    p.phase("rest")
    ok(f"both halves settled ({votes} secret votes), and an undo")

    p.tap("More", p.phone, exact=True)
    p.tap("Skip the next round", p.phone)
    p.phone.wait_text("You're skipping the next round")
    p.tap("More", p.phone, exact=True)
    p.tap("Play the next round after all", p.phone)
    wait_for(lambda: not p.night()["players"][-1]["skip"], "the guest to be back in")
    ok("a guest's phone knew its own matches all round, kept the draw a secret, and skipped a round and came back")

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
        else p.tablet.click("document.querySelector('a.rm-go')")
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
    shots, chromium = options(sys.argv[1:])
    with app_and_browser(chromium) as (server, browser):
        play(Party(browser, server.base, shots))
    print("\nAll good.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
