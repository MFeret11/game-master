"""Browser smoke test for Household Quarrel: a whole game, the way people play it.

Opens the TV page, the judge's phone (/judge) and a player's phone in headless
Chromium, then plays: the phone joins Red, buzzes the face-off, the judge taps answers,
strikes and undo, play or pass, the steal, and every round to the final scores. Then
Peril opens on the TV and the judge's phone follows. Fails on any JavaScript error.

Usage:  uv run python tools/smoke_survey.py [--shots folder] [path/to/chromium]
Not part of `pytest` (it needs Chromium).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke import ROOT, STEP_PAUSE, Browser, Page, Server, free_port, ok, options, running, wait_for  # noqa: E402

CLUES = ROOT / "data" / "clues.db"


def main() -> int:
    shots, chromium = options(sys.argv[1:])
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        if CLUES.exists():                                     # for the switch to Peril at the end
            (work / "data").mkdir()
            shutil.copy(CLUES, work / "data" / "clues.db")
        server = Server(free_port(), work / "data")
        with running(server, chromium, work) as browser:
            play(browser, server.base, shots)
            update(browser, server)
    print("\nAll good.")
    return 0


def state(base: str) -> dict:
    return json.load(urllib.request.urlopen(f"{base}/api/survey/card"))["card"]


def play(browser: Browser, base: str, shots: Path | None) -> None:
    def shoot(page: Page, name: str) -> None:
        """With --shots: a picture of this page."""
        if shots:
            time.sleep(0.5)
            (shots / f"quarrel-{name}.png").write_bytes(page.picture())

    tv = Page(browser, f"{base}/survey", 1920, 1080, mobile=False)
    tv.wait_text("Press any button")
    phone = Page(browser, f"{base}/buzz?game=survey", 390, 844, mobile=True)   # a player's phone, in before the judge
    phone.tap("Red")
    tv.key("Enter")
    tv.wait_text("Quarrel!", "Players: scan this", "Judge: scan this", "1 phone", "/buzz?game=survey")
    assert tv.js("document.documentElement.scrollHeight <= innerHeight"), "the setup screen doesn't fit the TV"
    shoot(tv, "0-codes")
    judge = Page(browser, f"{base}/judge", 390, 780, mobile=True)   # the same page as Peril's: it follows the TV
    tv.wait_text("Judge is ready")
    judge.tap("6", exact=True)                                 # the longest game has a bigger finish
    tv.wait_text("6 rounds", "double, then quadruple")
    judge.tap("Teams are ready")
    judge.wait_text("double, then quadruple")
    judge.tap("Back to setup")
    judge.tap("3", exact=True)                                 # three rounds
    tv.wait_text("3 rounds", "1 phone")
    shoot(judge, "1-setup")
    ok("a phone buzzer joined Red before the judge was there; then setup from the judge's phone")

    judge.tap("Teams are ready")
    judge.wait_text("Tell them how it works", "double, then triple")
    shoot(judge, "1b-rules")
    judge.tap("Start the game")
    judge.wait_text("Read it out loud")
    question = state(base)["round"]["question"]
    assert not any(a["text"] for a in state(base)["round"]["answers"]), "the judge has the answers before the question is read out"
    # The TV has neither the question nor the answers yet.
    tv.wait_text("Listen for the question")
    assert question.casefold() not in tv.text().casefold(), "the question is on the TV before the judge shows it"
    tiles = tv.js("[...document.querySelectorAll('.sv-tile')].map((t) => t.innerText).join(' | ')") or ""
    assert tiles.strip(" |"), "the board's tiles should be on the TV"
    shoot(judge, "2-read")
    judge.tap("Show it on the TV")
    wait_for(lambda: all(a["text"] for a in state(base)["round"]["answers"]), "the judge to get the answers")
    words = [a["text"] for a in state(base)["round"]["answers"]]
    wait_for(lambda: all(w.casefold() in judge.text().casefold() for w in words), "the judge to see every answer")
    assert not any(w.upper() in tv.text().upper() for w in words), "an answer is on the TV before it's up"
    shoot(judge, "2b-waiting")
    tv.wait_text(question)
    judge.wait_text("Waiting for a buzz")
    ok("the question waits for the judge's tap")

    judge.js("window.__buzzes = 0; navigator.vibrate = (p) => { if (Array.isArray(p)) window.__buzzes++; return true; }")
    phone.wait_text("BUZZ")
    phone.js("document.querySelector('.buzz-button').dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))")
    phone.wait_text("You're in")
    tv.wait_text("Red buzzed!")
    judge.wait_text("Red buzzed in")
    assert judge.js("window.__buzzes") == 1, "the judge's phone should buzz once when a team does"
    shoot(judge, "3-buzzed")

    def answer():
        """Hold the first answer that isn't up yet."""
        wait_for(lambda: judge.js("!!document.querySelector('.host-answers button:not(:disabled)')"), "answers to open")
        time.sleep(STEP_PAUSE)
        up = sum(a["up"] for a in state(base)["round"]["answers"])
        first = "document.querySelector('.host-answers button:not(:disabled)')"
        judge.hold(first, 0.1)
        judge.wait_text("Keep holding")
        time.sleep(0.6)
        assert sum(a["up"] for a in state(base)["round"]["answers"]) == up, "a quick tap showed the room an answer"
        judge.hold(first)
        wait_for(lambda: sum(a["up"] for a in state(base)["round"]["answers"]) > up, "the answer to go up")

    slip = "document.querySelectorAll('.host-answers button')[2]"
    judge.js(f"{slip}.style.setProperty('--held', '0ms'); {slip}.classList.add('held')")   # as it looks when held
    shoot(judge, "3b-holding")
    judge.js(f"{slip}.classList.remove('held')")
    answer()
    tv.wait_text(words[0].upper(), "Red wins the face-off!")   # the #1 answer wins it on the spot
    judge.wait_text("Play or pass?")
    shoot(judge, "4-choose")
    judge.tap("Play")
    tv.wait_text("Red playing")
    shoot(judge, "5-play")
    for n in range(1, 4):
        judge.tap("✗ Strike")
        wait_for(lambda: state(base)["round"]["strikes"] == n, f"strike {n}")
    judge.tap("↶ Undo")                                        # one too many: take it back, then again
    wait_for(lambda: state(base)["round"]["strikes"] == 2, "the strike to be undone")
    judge.tap("✗ Strike")
    judge.wait_text("Blue can steal")
    judge.js("document.querySelector('.host-btn.bad').click()")   # one tap too many, right after the third strike
    time.sleep(0.3)
    assert state(base)["round"]["phase"] == "steal", "an extra tap on Strike ended the round"
    tv.wait_text("Blue: steal it!")
    shoot(judge, "6-steal")
    judge.tap("✗ Missed")
    tv.wait_text("Red keeps it")
    judge.tap("Show the rest")
    tv.wait_text(words[-1].upper())
    shoot(judge, "7-over")
    ok("a round: answer up, Red plays, three strikes, an undo, steal missed, rest shown")

    for number in (2, 3):                                      # Blue clears the board
        judge.tap("Next round")
        judge.wait_text(f"Round {number} of 3")
        if number == 2:
            # Nobody's buzzer worked: the judge says who was first. Red misses,
            # so anything on the board wins it for Blue.
            judge.tap("Red", exact=True)
            judge.tap("✗ Not up there")
            tv.wait_text("Blue: your turn")
        else:
            judge.tap("Blue", exact=True)
        answer()
        judge.wait_text("Play or pass?")
        tv.wait_text(state(base)["round"]["question"])          # shown by now, even if the judge forgot
        judge.tap("Play")
        judge.wait_text("Blue plays")
        count = len(state(base)["round"]["answers"])
        for up in range(2, count + 1):
            wait_for(lambda: judge.js("document.querySelectorAll('.host-answers .up').length") == up - 1,
                     "the judge's phone to catch up")
            answer()
            wait_for(lambda: sum(a["up"] for a in state(base)["round"]["answers"]) == up, f"answer {up} up")
    tv.wait_text("Triple points")
    judge.tap("Final scores")
    tv.wait_text("Household Quarrel champions", "Blue")
    ok("three rounds (face-offs: a miss, then the other side's answer wins), last one triple, final scores")

    # The finished game stays on the TV: with no judge on, it shows the judge's code.
    assert not tv.js("!!document.querySelector('.judge-lost')"), "the judge is on: no code"
    judge.goto("about:blank")
    tv.wait_text("Judge: scan this")
    shoot(tv, "8-winner-no-judge")
    judge.goto(f"{base}/judge")
    judge.wait_text("Play again")
    wait_for(lambda: "scan this" not in tv.text(), "the corner code to go")
    ok("a finished game with no judge shows the judge's code")

    judge.tap("Play again")
    judge.tap("New game")                                      # the "are you sure?" box
    judge.wait_text("Set up the game")
    tv.wait_text("Press any button")
    judge.tap("Teams are ready")
    judge.tap("Start the game")                                # the title screen steps aside
    wait_for(lambda: tv.js("!document.querySelector('.title-screen')"), "the title screen to go")

    # Peril on the TV: the judge's phone follows without scanning anything.
    tv.goto(f"{base}/peril")
    judge.wait_text("Set up the game" if CLUES.exists() else "How hard should it be?")   # no clues, no board yet
    ok("play again, then Peril on the TV: the judge's phone followed")
    for page, name in ((tv, "TV"), (judge, "judge's phone"), (phone, "phone buzzer")):
        assert not page.errors(), f"JavaScript errors on the {name}: {page.errors()}"


def update(browser: Browser, server: Server) -> None:
    """Game Master is updated and opened again while the judge's phone stays on: its page loads itself again."""
    judge = Page(browser, f"{server.base}/judge", 390, 780, mobile=True)
    judge.wait_text("Set up the game" if CLUES.exists() else "How hard should it be?")
    judge.js("window.__loaded = 'before'")
    server.stop()
    server.start()
    wait_for(lambda: judge.js("!document.querySelector('#banner.on, .offline #banner')"), "the phone to be back")
    time.sleep(6)                                              # the longest a phone waits between tries
    assert judge.js("window.__loaded") == "before", "the page loaded again with nothing new"
    server.stop()
    os.utime(ROOT / "static" / "judge" / "judge.js")           # what an update looks like
    server.start()
    wait_for(lambda: judge.js("document.readyState === 'complete' && !window.__loaded"), "the page to load itself again")
    ok("after an update, the judge's page loaded itself again; after a plain restart it didn't")


if __name__ == "__main__":
    sys.exit(main())
