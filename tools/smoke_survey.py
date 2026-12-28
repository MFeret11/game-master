"""Browser smoke test for Household Quarrel: a whole game, the way people play it.

Opens the TV page, the judge's phone (/judge) and a player's phone in headless
Chromium, then plays: the phone joins Red, buzzes the face-off, the judge taps answers,
strikes and undo, play or pass, the steal, and every round to the final scores. Then
Peril opens on the TV and the judge's phone follows. Fails on any JavaScript error.

Usage:  uv run python tools/smoke_survey.py [--shots folder] [path/to/chromium]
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke import Browser, Server, free_port, wait_for  # noqa: E402

STEP_PAUSE = 0.45   # the judge's buttons ignore taps just after the game moves on (STEP_PAUSE_MS in judge.js)

LONG_HOLD = 1.0      # some buttons take no taps for this long after a step (LONG_HOLD_MS in judge.js)
SHOTS: Path | None = None   # --shots folder

# Collects JavaScript errors on every page, checked after each step.
CATCH_ERRORS = ("window.__errors = [];"
                "addEventListener('error', (e) => __errors.push(String(e.message)));"
                "addEventListener('unhandledrejection', (e) => __errors.push(String(e.reason)));")


def ok(text):
    print(f"ok  {text}")


class Page:
    def __init__(self, browser: Browser, url: str, width: int, height: int, mobile: bool):
        self.b = browser
        context = browser.call("Target.createBrowserContext")["browserContextId"]
        target = browser.call("Target.createTarget", url="about:blank", browserContextId=context)["targetId"]
        self.session = browser.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
        browser.call("Emulation.setDeviceMetricsOverride", self.session, width=width, height=height,
                     deviceScaleFactor=1, mobile=mobile)
        browser.call("Page.enable", self.session)
        browser.call("Page.addScriptToEvaluateOnNewDocument", self.session, source=CATCH_ERRORS)
        browser.call("Page.navigate", self.session, url=url)

    def js(self, expression: str):
        result = self.b.call("Runtime.evaluate", self.session, expression=expression,
                             awaitPromise=True, returnByValue=True)
        return result.get("result", {}).get("value")

    def text(self) -> str:
        return self.js("document.body ? document.body.innerText : ''") or ""

    def wait_text(self, *needles: str, timeout: float = 15) -> None:
        # Case doesn't count: innerText comes back as displayed, and some headings are uppercase.
        wait_for(lambda: all(n.casefold() in self.text().casefold() for n in needles), f"{needles} on screen", timeout)

    def tap(self, label: str, exact: bool = False) -> None:
        """Click the first enabled button whose text starts with (or is) label, once it's there."""
        test = "t === l" if exact else "t.startsWith(l)"
        find = (f"(() => {{ const l = {json.dumps(label)}; return [...document.querySelectorAll('button')]"
                f".find((b) => {{ const t = b.innerText.trim(); return !b.disabled && {test}; }}); }})()")
        wait_for(lambda: self.js(f"Boolean({find})"), f"button {label!r}")
        wait_for(lambda: self.js("!document.querySelector('.fx-layer .fx')"), "the takeover to end")
        time.sleep(STEP_PAUSE)
        self.js(f"{find}.click()")

    def shoot(self, name: str) -> None:
        """With --shots: a picture of this page."""
        if SHOTS:
            time.sleep(0.5)
            data = self.b.call("Page.captureScreenshot", self.session, format="png")["data"]
            (SHOTS / f"quarrel-{name}.png").write_bytes(base64.b64decode(data))

    def errors(self) -> list:
        return self.js("window.__errors || []") or []


CLUES = Path(__file__).resolve().parent.parent / "data" / "clues.db"


def main() -> int:
    global SHOTS
    if "--shots" in sys.argv:
        at = sys.argv.index("--shots")
        SHOTS = Path(sys.argv[at + 1])
        SHOTS.mkdir(parents=True, exist_ok=True)
        del sys.argv[at:at + 2]
    chromium = (sys.argv[1] if len(sys.argv) > 1 else None) or next(
        (c for c in ("chromium", "chromium-browser", "google-chrome") if shutil.which(c)), None)
    if not chromium:
        print("Chromium not found. Pass its path: tools/smoke_survey.py /path/to/chromium")
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        if CLUES.exists():                                     # for the switch to Peril at the end
            (work / "data").mkdir()
            shutil.copy(CLUES, work / "data" / "clues.db")
        port = free_port()
        server = Server(port, work / "data")
        server.start()
        browser = Browser(chromium, free_port(), work)
        base = f"http://127.0.0.1:{port}"
        try:
            play(browser, base)
        finally:
            browser.close()
            server.stop()
    print("\nAll good.")
    return 0


def state(base: str) -> dict:
    return json.load(urllib.request.urlopen(f"{base}/api/survey/card"))["card"]


def play(browser: Browser, base: str) -> None:
    tv = Page(browser, f"{base}/survey", 1920, 1080, mobile=False)
    tv.wait_text("Press any button")
    phone = Page(browser, f"{base}/buzz?game=survey", 390, 844, mobile=True)   # a player's phone, in before the judge
    phone.tap("Red")
    tv.js("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))")
    tv.wait_text("Quarrel!", "Players: scan this", "Judge: scan this", "1 phone", "/buzz?game=survey")
    assert tv.js("document.documentElement.scrollHeight <= innerHeight"), "the setup screen doesn't fit the TV"
    tv.shoot("0-codes")
    judge = Page(browser, f"{base}/judge", 390, 780, mobile=True)   # the same page as Peril's: it follows the TV
    tv.wait_text("Judge is ready")
    judge.tap("6", exact=True)                                 # the longest game has a bigger finish
    tv.wait_text("6 rounds", "double, then quadruple")
    judge.tap("Teams are ready")
    judge.wait_text("double, then quadruple")
    judge.tap("Back to setup")
    judge.tap("3", exact=True)                                 # three rounds
    tv.wait_text("3 rounds", "1 phone")
    judge.shoot("1-setup")
    ok("a phone buzzer joined Red before the judge was there; then setup from the judge's phone")

    judge.tap("Teams are ready")
    judge.wait_text("Tell them how it works", "double, then triple")
    judge.shoot("1b-rules")
    judge.tap("Start the game")
    judge.wait_text("Read it out loud")
    question = state(base)["round"]["question"]
    words = [a["text"] for a in state(base)["round"]["answers"]]
    assert all(w.casefold() in judge.text().casefold() for w in words), "the judge should see every answer"
    # The TV has neither the question nor the answers yet.
    tv.wait_text("Listen for the question")
    assert question.casefold() not in tv.text().casefold(), "the question is on the TV before the judge shows it"
    tiles = tv.js("[...document.querySelectorAll('.sv-tile')].map((t) => t.innerText).join(' | ')") or ""
    assert tiles.strip(" |"), "the board's tiles should be on the TV"
    assert not any(w.upper() in tiles.upper() for w in words), "an answer is on the TV before it's up"
    judge.shoot("2-read")
    judge.tap("Show it on the TV")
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
    judge.shoot("3-buzzed")

    def answer():
        """Tap the first answer that isn't up yet, then the button that puts it up."""
        wait_for(lambda: judge.js("!!document.querySelector('.host-answers button:not(:disabled)')"), "answers to open")
        time.sleep(STEP_PAUSE)
        up = sum(a["up"] for a in state(base)["round"]["answers"])
        judge.js("document.querySelector('.host-answers button:not(:disabled)').click()")
        time.sleep(0.2)
        assert sum(a["up"] for a in state(base)["round"]["answers"]) == up, "one tap showed the room an answer"
        judge.tap("Show #")

    judge.js("document.querySelectorAll('.host-answers button')[2].click()")   # a slip: picked, then changed
    judge.shoot("3b-picked")
    answer()
    tv.wait_text(words[0].upper(), "Red wins the face-off!")   # the #1 answer wins it on the spot
    judge.wait_text("Play or pass?")
    judge.shoot("4-choose")
    time.sleep(LONG_HOLD)
    judge.tap("Play")
    tv.wait_text("Red playing")
    judge.shoot("5-play")
    for n in range(1, 4):
        judge.tap("✗ Strike")
        wait_for(lambda: state(base)["round"]["strikes"] == n, f"strike {n}")
    judge.tap("↶ Undo")                                        # one too many: take it back, then again
    wait_for(lambda: state(base)["round"]["strikes"] == 2, "the strike to be undone")
    judge.tap("✗ Strike")
    tv.wait_text("Blue: steal it!")
    judge.shoot("6-steal")
    judge.js("document.querySelector('.host-btn.bad').click()")   # one tap too many after the third strike
    time.sleep(0.3)
    assert state(base)["round"]["phase"] == "steal", "an extra tap on Strike ended the round"
    time.sleep(LONG_HOLD)
    judge.tap("✗ Missed")
    tv.wait_text("Red keeps it")
    time.sleep(LONG_HOLD)
    judge.tap("Show the rest")
    tv.wait_text(words[-1].upper())
    judge.shoot("7-over")
    ok("a round: answer up, Red plays, three strikes, an undo, steal missed, rest shown")

    for number in (2, 3):                                      # Blue clears the board
        time.sleep(LONG_HOLD)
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
        time.sleep(LONG_HOLD)
        answer()
        judge.wait_text("Play or pass?")
        time.sleep(LONG_HOLD)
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
    time.sleep(LONG_HOLD)
    judge.tap("Final scores")
    tv.wait_text("Household Quarrel champions", "Blue")
    ok("three rounds (face-offs: a miss, then the other side's answer wins), last one triple, final scores")

    # The finished game stays on the TV: with no judge on, it shows the judge's code.
    assert not tv.js("!!document.querySelector('.judge-lost')"), "the judge is on: no code"
    browser.call("Page.navigate", judge.session, url="about:blank")
    tv.wait_text("Judge: scan this")
    tv.shoot("8-winner-no-judge")
    browser.call("Page.navigate", judge.session, url=f"{base}/judge")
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
    browser.call("Page.navigate", tv.session, url=f"{base}/peril")
    judge.wait_text("Set up the game" if CLUES.exists() else "How hard should it be?")   # no clues, no board yet
    ok("play again, then Peril on the TV: the judge's phone followed")
    for page, name in ((tv, "TV"), (judge, "judge's phone"), (phone, "phone buzzer")):
        assert not page.errors(), f"JavaScript errors on the {name}: {page.errors()}"


if __name__ == "__main__":
    sys.exit(main())
