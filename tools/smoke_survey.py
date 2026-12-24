"""Browser smoke test for Household Quarrel: a whole game, the way people play it.

Opens the TV page, the judge's card (a phone) and a player's phone buzzer in
headless Chromium, then plays: the phone joins Red (the TV shows it), buzzes
the face-off, the judge taps answers and strikes on the card, play or pass, the
steal, and every round to the final scores. Fails on any JavaScript error.

Usage:  uv run python tools/smoke_survey.py [path/to/chromium]
Not part of `pytest` (it needs Chromium).
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke import Browser, Server, free_port, wait_for  # noqa: E402

STEP_PAUSE = 0.7   # buttons ignore presses just after the game moves on (STEP_PAUSE_MS in survey.js)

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

    def errors(self) -> list:
        return self.js("window.__errors || []") or []


def main() -> int:
    chromium = (sys.argv[1] if len(sys.argv) > 1 else None) or next(
        (c for c in ("chromium", "chromium-browser", "google-chrome") if shutil.which(c)), None)
    if not chromium:
        print("Chromium not found. Pass its path: tools/smoke_survey.py /path/to/chromium")
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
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
    tv.js("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))")
    tv.wait_text("Quarrel!", "New game")
    tv.tap("New game")
    tv.wait_text("Phone buzzers", "Judge's card", "no phones yet")
    tv.tap("3", exact=True)                                    # three rounds
    wait_for(lambda: tv.js("document.querySelector('.jp-seg .on')?.innerText") == "3", "3 rounds picked")

    phone = Page(browser, f"{base}/buzz?game=survey", 390, 844, mobile=True)
    phone.tap("Red")
    tv.wait_text("1 phone", "A phone joined Red")
    ok("setup: a phone buzzer joined Red and the TV showed it")

    judge = Page(browser, f"{base}/card", 390, 844, mobile=True)
    judge.wait_text("Waiting for the game to start")
    tv.tap("Start the game")
    judge.wait_text("Face-off")
    # The TV never has the answers; the judge's card does.
    words = [a["text"] for a in state(base)["round"]["answers"]]
    # (Only the board's tiles: a short answer like "Red" can also be a team name or button.)
    tiles = tv.js("[...document.querySelectorAll('.sv-tile')].map((t) => t.innerText).join(' | ')") or ""
    assert tiles.strip(" |"), "the board's tiles should be on the TV"
    assert not any(w.upper() in tiles.upper() for w in words), "an answer is on the TV before it's up"

    phone.wait_text("BUZZ")
    phone.js("document.querySelector('.buzz-button').dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))")
    phone.wait_text("You're in")
    tv.wait_text("Red buzzed!")
    judge.wait_text("Red buzzed")
    ok("face-off: the phone buzzed in, the TV and the judge's card show it")

    # The judge taps the top answer on the card; it flips up on the TV.
    time.sleep(STEP_PAUSE)
    judge.js("document.querySelector('.card-answer').click()")
    tv.wait_text(words[0].upper())
    tv.wait_text("Red wins the face-off!")              # the #1 answer wins it on the spot
    judge.tap("Red plays")
    tv.wait_text("Red playing")
    for n in range(1, 4):
        judge.tap("Strike")
        wait_for(lambda: state(base)["round"]["strikes"] == n, f"strike {n}")
    tv.wait_text("Blue: steal it!")
    judge.tap("Steal missed")
    tv.wait_text("Red keeps it")
    judge.tap("Show the rest")
    tv.wait_text(words[-1].upper())
    ok("a round from the judge's card: answer up, Red plays, three strikes, steal missed, rest shown")

    for number in (2, 3):                                      # Blue clears the board
        judge.tap("Next round")
        judge.wait_text(f"Round {number} of 3")
        if number == 2:
            # Nobody buzzed on a phone: the judge says who was first. Red misses,
            # so anything on the board wins it for Blue.
            judge.tap("Red first")
            judge.tap("Not on the board")
            tv.wait_text("Blue: your turn")
        else:
            judge.tap("Blue first")
        wait_for(lambda: judge.js("!!document.querySelector('.card-answer:not(:disabled)')"), "answers to open")
        time.sleep(STEP_PAUSE)
        judge.js("document.querySelector('.card-answer').click()")
        judge.wait_text("play or pass")
        judge.tap("Blue plays")
        judge.wait_text("Blue playing")
        time.sleep(STEP_PAUSE)
        count = len(state(base)["round"]["answers"])
        for up in range(2, count + 1):
            # The card has redrawn with the last answer greyed out, as the judge would see it.
            wait_for(lambda: judge.js("document.querySelectorAll('.card-answer:disabled').length") == up - 1,
                     "the card to catch up")
            next_answer = "[...document.querySelectorAll('.card-answer')].find((b) => !b.disabled)"
            judge.js(f"{next_answer}.click()")
            wait_for(lambda: sum(a["up"] for a in state(base)["round"]["answers"]) == up, f"answer {up} up")
    tv.wait_text("Triple points")
    judge.tap("Final scores")
    tv.wait_text("Household Quarrel champions", "Blue")
    ok("three rounds (face-offs: a miss, then the other side's answer wins), last one triple, final scores")

    tv.tap("Play again")
    tv.tap("New game")                                         # the "are you sure?" box
    tv.wait_text("Press any button")
    for page, name in ((tv, "TV"), (judge, "judge's card"), (phone, "phone")):
        assert not page.errors(), f"JavaScript errors on the {name}: {page.errors()}"
    ok("play again; no JavaScript errors anywhere")


if __name__ == "__main__":
    sys.exit(main())
