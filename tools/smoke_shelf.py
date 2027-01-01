"""An evening on the shelf in a browser, with the TV and the tablet: rivals, the split, a whole-room game,
a split round, the playoffs, picking and adding games, and the TV on its own with a controller.

    uv run python tools/smoke_shelf.py [--half 1|2] [--shots folder] [path/to/chromium]

The halves (the evening with a tablet; the timer, the list, and the TV alone) don't need each other: on a slow
computer, run one at a time.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

from smoke import Page, app_and_browser, ok, options, wait_for

A, B, START, RIGHT = 0, 1, 9, 15
NAMES = ["Sam", "Jordan", "Alex", "Casey", "Morgan", "Taylor", "Riley", "Drew", "Quinn", "Avery", "Jamie", "Robin", "Kerry", "Lee", "Noel", "Pat", "Shay-Alexandra"]
EARLY = 7                                          # here before the split, which the TV shows a pair at a time
# Anything on the TV that sticks out of the screen, or words that don't fit what they're in.
SPILLS = """[...document.querySelectorAll('#bar button, .choice, #page > *, .things li, .side-list, .pairs div, .match, .team span, #above, .plank .box:not(.gone), .words, .lying')]
  .filter((el) => el.offsetWidth && (() => { const r = el.getBoundingClientRect();
    return r.left < -1 || r.top < -1 || r.right > innerWidth + 1 || r.bottom > innerHeight + 1 || (!el.matches('.facing, .choice, h2') && (el.scrollWidth > el.clientWidth + 3 || el.scrollHeight > el.clientHeight + 3)); })())
  .map((el) => el.className + ': ' + el.textContent.slice(0, 40))"""


def play(base: str, browser, shots: Path | None, halves: tuple[int, ...]) -> None:
    def picture(page: Page, name: str) -> None:
        if shots:
            time.sleep(.5)                        # let the boxes land
            (shots / f"{name}.png").write_bytes(page.picture())

    def fits(what: str) -> None:
        time.sleep(1.2)
        assert not (spills := tv.js(SPILLS)), f"{what}: {spills}"

    def act(action: str, **args) -> None:
        body = json.dumps({"action": action, **args}).encode()
        urllib.request.urlopen(urllib.request.Request(f"{base}/api/shelf", body, {"Content-Type": "application/json"}))

    def with_tablet() -> None:
        tablet.tap("People", exact=True)
        tablet.wait_text("Nobody yet")
        for name in NAMES[:2]:
            tablet.js(f"(() => {{ const el = document.getElementById('name'); el.value = {json.dumps(name)}; el.dispatchEvent(new Event('input')); el.form.requestSubmit(); }})()")
            tablet.wait_text(name)
        for name in NAMES[2:EARLY]:
            act("add_player", name=name)
        tablet.wait_text(f"{EARLY} here")
        tablet.tap("Show the names")
        tv.wait_text("Find your rival", NAMES[EARLY - 1])
        for one, other in zip(NAMES[:4:2], NAMES[1:4:2]):
            tablet.tap(one, exact=True)
            tablet.wait_text(f"Now tap {one}'s rival")
            tablet.tap(other, exact=True)
            tablet.wait_text("Tap two names")
        tv.wait_text("Sam", "vs.")
        fits("the rivals")
        picture(tv, "2-rivals")
        picture(tablet, "2-tablet-people")
        tablet.tap("Split into Red and Blue")
        tablet.wait_text("Look at the TV")
        tv.wait_text("vs.")
        time.sleep(3)
        picture(tv, "3-splitting")
        wait_for(lambda: tv.js("Boolean(document.querySelector('.sides.done'))"), "the split to finish", 40)
        for name in NAMES[EARLY:]:                     # latecomers
            act("add_player", name=name)
        tv.wait_text(NAMES[-1])
        fits("the teams")
        picture(tv, "4-teams")
        tablet.wait_text("Split them again")
        ok("names went in on the tablet, rivals paired up, and the TV split them")

        tablet.tap("Play", exact=True)
        tablet.tap("Whole-room game")
        tablet.wait_text("Drawing")
        tablet.wait_text("The whole room plays", timeout=20)
        tv.wait_text("Open it", "Swap it")
        fits("the box")
        picture(tv, "5-box")
        tablet.tap("Open the box")
        tv.wait_text("What you need")
        picture(tv, "6-open")
        tablet.tap("We played it")
        tv.wait_text("46 games left, 1 played")
        ok("a whole-room game: drawn, opened, played, and off the shelf")

        tablet.wait_text("someone new each time")
        tablet.tap("Split round")
        wait_for(lambda: tv.js("Boolean(document.querySelector('#call .lands'))"), "the first match to be called", 20)
        assert not (spills := tv.js(SPILLS)), f"a call: {spills}"
        picture(tv, "7-call")
        tablet.tap("Skip the show")
        wait_for(lambda: tv.js("Boolean(document.querySelector('.board'))"), "the board, once the show was skipped", 3)
        tablet.wait_text("Blue won the round")
        tv.wait_text("Split round:", "We played them all")
        fits("a split round")
        picture(tv, "7-split")
        picture(tablet, "7-tablet-split")
        before = tablet.js("document.querySelector('.card h3').textContent")
        tablet.tap("Swap it")
        wait_for(lambda: tablet.js("document.querySelector('.card h3').textContent") != before, "the swap")
        tablet.tap("Show it on the TV")
        tv.wait_text("Back to the games")
        fits("a match's box")
        picture(tv, "7-match-box")
        tablet.tap("Back to all of them")
        wait_for(lambda: "Back to all of them" not in tablet.js("document.body.textContent"), "the tablet to catch up")
        tablet.js("document.querySelector('.btn.side.red').click()")
        wait_for(lambda: tv.js("document.querySelectorAll('.board .lost').length") == 1, "the side that lost to fade")
        fits("a match that's over")
        picture(tv, "7-won")
        picture(tablet, "7-tablet-won")
        tablet.tap("Red won the round")
        tv.wait_text("Whole room")
        wait_for(lambda: tv.js("document.getElementById('score').textContent") == "Red 10 Blue", "the score on the TV")
        act("show", scene="teams")
        tv.wait_text("Red 1", "· 1")
        fits("the teams, with wins")
        picture(tv, "7-teams-won")
        act("set_score", red=4, blue=2)
        tv.wait_text("Red won the season", "tied for 2 spots", "A quick game settles a tie")
        fits("the teams, once the season is won")
        picture(tv, "7-season-won")
        tablet.tap("People", exact=True)
        tablet.wait_text("First to four takes the season")
        picture(tablet, "7-tablet-points")
        tablet.tap("Play", exact=True)
        tablet.wait_text("Red won the season", "Time for the playoffs")
        picture(tablet, "7-tablet-season-won")
        act("show", scene="shelf")
        ok("a split round: one was swapped, one opened, who won was tapped in, all played")

        tablet.tap("Playoffs")
        tablet.wait_text("pick one", timeout=20)
        tv.wait_text("Playoffs: pick one")
        fits("the playoffs")
        picture(tv, "8-playoffs")
        tablet.tap("Show it on the TV")
        tablet.tap("We played")
        tv.wait_text("Whole room")
        ok("the playoffs: three to pick from, one played")

    def the_rest() -> None:
        act("pick_up", game="Penny Stack")
        tv.wait_text("Open it")
        act("start_clock")
        tv.wait_text("0:5")
        picture(tv, "9-timer")
        tablet.tap("Put it back")
        tv.wait_text("Supplies")
        act("show", scene="supplies")
        tv.wait_text("What tonight's games need")
        fits("the supplies")
        picture(tv, "10-supplies")
        act("show", scene="shelf")
        ok("a timer, and the supplies for the whole evening")

        tablet.tap("Games", exact=True)
        tablet.tap("Pick", exact=True)
        tablet.wait_text("♥ Picked")
        picture(tablet, "11-tablet-games")
        tablet.tap("Add a game")
        tablet.js("(() => { const el = document.getElementById('game-name'); el.value = 'Egg Drop'; el.dispatchEvent(new Event('input')); })()")
        tablet.tap("1v1", exact=True)
        picture(tablet, "12-tablet-add")
        tablet.tap("Save", exact=True)
        tablet.wait_text("48 games", "Egg Drop")
        tv.wait_text("Egg Drop")
        assert not tablet.errors(), tablet.errors()
        tablet.close()
        ok("a new game went on the shelf")

        act("new_evening")                             # the first half's people have gone home
        for name in NAMES[:6]:
            act("add_player", name=name)
        act("split_teams")
        act("draw_split")
        tv.js("window.__addPad(0)")
        wait_for(lambda: tv.js("Boolean(document.querySelector('#call .team'))"), "the first match to be called", 20)
        tv.press(0, A)
        wait_for(lambda: tv.js("Boolean(document.querySelector('.board'))"), "the call to be skipped", 1.5)
        ok("a button skips the calling")

        # Two on each team: they're all in the playoffs, and nobody plays their own team first.
        act("new_evening")
        for name in NAMES[:4]:
            act("add_player", name=name)
        act("split_teams")
        act("skip_show")
        act("set_score", red=4, blue=1)
        tv.wait_text("Semifinals:")
        red = tv.js("[...document.querySelectorAll('.side-list.red p')].map((p) => p.textContent.split(' · ')[0])")
        semis = tv.js("document.querySelector('.playoffs').textContent").split("Semifinals: ")[1].split(". The winners")[0].split(", ")
        assert len(red) == 2 and all(sum(name in red for name in semi.split(" vs. ")) == 1 for semi in semis), semis
        ok("the season won, and the semifinals with two from each team")

        # The TV on its own: nobody with a tablet or a phone.
        act("new_evening")
        tv.wait_text("48 games")
        time.sleep(1)
        tv.press(0, A)                                 # Whole room, where a controller starts
        tv.wait_text("Open it", timeout=20)
        time.sleep(1)
        tv.press(0, A)
        wait_for(lambda: tv.js("Boolean(document.querySelector('.cube.open'))"), "the box to open")
        tv.press(0, B)
        tv.wait_text("Split round")
        time.sleep(1)
        tv.press(0, RIGHT)
        tv.press(0, A)
        tv.wait_text("do some people judge?")
        picture(tv, "13-ask")
        tv.press(0, RIGHT)
        tv.press(0, A)
        tv.wait_text("How many on a side?")
        assert not tv.js("(() => { const r = document.querySelector('.ask-box').getBoundingClientRect(); return r.top < 0 || r.bottom > innerHeight; })()"), "the question doesn't fit"
        for _ in range(4):
            tv.press(0, RIGHT)
        tv.press(0, A)
        tv.wait_text("We played them all", timeout=20)
        time.sleep(1)
        tv.press(0, START)
        tv.wait_text("Undo the draw")
        tv.press(0, RIGHT)
        tv.press(0, A)
        tv.wait_text("Whole room")
        ok("the TV alone, with a controller: a game, a split round, and Undo")

        act("pick_up", game="Peril")
        act("play")
        wait_for(lambda: "/peril" in tv.js("location.href"), "Peril to open")
        act("stop_playing")
        wait_for(lambda: "/shelf" in tv.js("location.href"), "the shelf to come back")
        tv.wait_text("Play it here")
        assert not tv.errors(), tv.errors()
        ok("Peril opened from its box, and the shelf came back after it")

    tv = Page(browser, f"{base}/shelf", 1920, 1080, mobile=False, fake_pads=True)
    tablet = Page(browser, f"{base}/host", 820, 1180)
    tv.wait_text("47 games", "Whole room")
    tablet.wait_text("Whole-room game")
    fits("the shelf")
    picture(tv, "1-shelf")
    picture(tablet, "1-tablet")

    if 1 in halves:
        with_tablet()
    if 2 in halves:
        the_rest()


def main() -> int:
    args, halves = sys.argv[1:], (1, 2)
    if "--half" in args:
        at = args.index("--half")
        halves = (int(args[at + 1]),)
        del args[at:at + 2]
    shots, chromium = options(args)
    with app_and_browser(chromium) as (server, browser):
        play(server.base, browser, shots, halves)
    print("\nAll good.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
