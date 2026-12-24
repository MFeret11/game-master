"""Browser smoke test for game controllers on the Peril page (gamepad.js).

Fakes three controllers in headless Chromium: one picks Judge, one Blue, one
Purple (team 4). Checks the role picker, that the board gets four teams, that
only the judge drives the page, and that a team controller buzzes.

Two ways to fake them:
  (default)       in the browser, like a laptop with controllers plugged in.
  --server-pads   through the server's Linux input reader (gamemaster/gamepads.py),
                  the way the Batocera console works: each fake controller is a
                  pipe standing in for /dev/input/eventN, fed real kernel input
                  events (key codes and d-pad hat axes).

Usage:  uv run python tools/smoke_gamepad.py [--server-pads] [path/to/chromium]
Needs Chromium and the downloaded clues (data/clues.db). Not part of `pytest`.
"""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import urllib.request  # noqa: E402

from smoke import ROOT, Browser, Server, free_port, wait_for  # noqa: E402

A, B, X, START, UP, DOWN, LEFT, RIGHT = 0, 1, 2, 9, 12, 13, 14, 15

# Replaces navigator.getGamepads with controllers the test can press.
FAKE_PADS = """
window.__pads = [];
window.__addPad = (i) => {
  const pad = { index: i, id: 'Fake pad ' + i, connected: true, axes: [0, 0, 0, 0],
                buttons: Array.from({ length: 17 }, () => ({ pressed: false, value: 0 })) };
  window.__pads[i] = pad;
  const e = new Event('gamepadconnected'); e.gamepad = pad; window.dispatchEvent(e);
};
// Hold the button until the page has drawn two frames (gamepad.js reads the
// pads once a frame), so a slow machine can't miss a quick press.
const frames = (n) => new Promise((go) => { const f = () => (--n ? requestAnimationFrame(f) : go()); requestAnimationFrame(f); });
window.__press = async (i, b) => {
  window.__pads[i].buttons[b].pressed = true;
  await Promise.all([frames(2), new Promise((go) => setTimeout(go, 80))]);
  window.__pads[i].buttons[b].pressed = false;
  await Promise.all([frames(2), new Promise((go) => setTimeout(go, 80))]);
};
navigator.getGamepads = () => window.__pads.slice();
"""


# Linux input events, as the kernel sends them (see gamemaster/gamepads.py).
EVENT = struct.Struct("llHHi")
EV_KEY, EV_ABS = 0x01, 0x03
ABS_HAT0X, ABS_HAT0Y = 0x10, 0x11
KEY_CODE = {A: 0x130, B: 0x131, X: 0x133, START: 0x13B}
HAT = {UP: (ABS_HAT0Y, -1), DOWN: (ABS_HAT0Y, 1), LEFT: (ABS_HAT0X, -1), RIGHT: (ABS_HAT0X, 1)}
HOLD_SECONDS = 0.12
STEP_PAUSE = 0.7    # buttons ignore presses just after the game moves on (STEP_PAUSE_MS in peril.js)


class FakeInput:
    """Pretend /dev/input and /sys/class/input folders, with controllers made of pipes."""

    def __init__(self, folder: Path):
        self.dev, self.sys = folder / "input", folder / "sys"
        self.dev.mkdir()
        self.sys.mkdir()
        self.writers: dict[int, int] = {}

    def add(self, i: int):
        device = self.sys / f"event{i}" / "device"
        (device / "capabilities").mkdir(parents=True)
        (device / "name").write_text(f"Fake pad {i}\n")
        # The key bitmap: hex words of 64 codes each, highest first. Set BTN_SOUTH (A).
        words = [0] * (KEY_CODE[A] // 64 + 1)
        words[KEY_CODE[A] // 64] = 1 << (KEY_CODE[A] % 64)
        (device / "capabilities" / "key").write_text(" ".join(f"{w:x}" for w in reversed(words)) + "\n")
        pipe = self.dev / f"event{i}"
        os.mkfifo(pipe)
        # Held open for writing (read+write so it doesn't wait), so the server never reads end-of-file.
        self.writers[i] = os.open(pipe, os.O_RDWR | os.O_NONBLOCK)

    def send(self, i: int, kind: int, code: int, value: int):
        os.write(self.writers[i], EVENT.pack(0, 0, kind, code, value) + EVENT.pack(0, 0, 0, 0, 0))

    def press(self, i: int, button: int):
        if button in HAT:
            axis, value = HAT[button]
            self.send(i, EV_ABS, axis, value)
            time.sleep(HOLD_SECONDS)
            self.send(i, EV_ABS, axis, 0)
        else:
            self.send(i, EV_KEY, KEY_CODE[button], 1)
            time.sleep(HOLD_SECONDS)
            self.send(i, EV_KEY, KEY_CODE[button], 0)
        time.sleep(HOLD_SECONDS)


class PadServer(Server):
    """The game server with GM_GAMEPADS=1, reading the fake input folders."""

    def __init__(self, port: int, data: Path, fake: FakeInput):
        super().__init__(port, data)
        self.fake = fake

    def start(self):
        code = ("import pathlib, runpy, sys; import gamemaster.gamepads as g; "
                "g.INPUT_DIR = pathlib.Path(sys.argv[1]); g.SYS_INPUT = pathlib.Path(sys.argv[2]); "
                "runpy.run_module('gamemaster', run_name='__main__')")
        env = {**os.environ, "GM_PORT": str(self.port), "GM_DATA": str(self.data), "GM_GAMEPADS": "1"}
        self.proc = subprocess.Popen([sys.executable, "-c", code, str(self.fake.dev), str(self.fake.sys)],
                                     cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_for(lambda: urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/info"), "server up")


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--server-pads"]
    server_pads = "--server-pads" in sys.argv[1:]
    chromium = (args[0] if args else None) or next(
        (c for c in ("chromium", "chromium-browser", "google-chrome") if shutil.which(c)), None)
    if not chromium:
        print("Chromium not found. Pass its path: tools/smoke_gamepad.py /path/to/chromium")
        return 2
    clues = ROOT / "data" / "clues.db"
    if not clues.exists():
        print("Needs data/clues.db (run: uv run python -m gamemaster.clues)")
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "data").mkdir()
        shutil.copy(clues, tmp / "data" / "clues.db")
        fake = FakeInput(tmp) if server_pads else None
        server = PadServer(free_port(), tmp / "data", fake) if fake else Server(free_port(), tmp / "data")
        server.start()
        browser = Browser(chromium, free_port(), tmp)
        try:
            print("Controllers: " + ("through the server's input reader (like the console)" if fake else "in the browser"))
            run(browser, f"http://127.0.0.1:{server.port}", fake)
        finally:
            browser.close()
            server.stop()
    print("\nAll good.")
    return 0


def ok(text):
    print(f"ok  {text}")


def run(browser: Browser, base: str, fake: FakeInput | None = None):
    tv = browser.new_phone("about:blank")
    browser.call("Emulation.setDeviceMetricsOverride", tv.session, width=1920, height=1080,
                 deviceScaleFactor=1, mobile=False)
    browser.call("Page.enable", tv.session)
    if not fake:
        browser.call("Page.addScriptToEvaluateOnNewDocument", tv.session, source=FAKE_PADS)
    tv.goto(f"{base}/peril")

    def settle():
        """Wait like a judge does: until any takeover is gone and the buttons take presses again."""
        wait_for(lambda: tv.js("!document.querySelector('.fx-layer .fx')"), "the takeover to end")
        time.sleep(STEP_PAUSE)

    tv.wait_text("Pick a difficulty")
    if fake:
        def press(pad, *buttons, at_once=False):
            for b in buttons:
                if b == A and not at_once:
                    settle()
                fake.press(pad, b)
            time.sleep(0.15)          # let the page draw what the server sent

        def add_pad(i):
            fake.add(i)
    else:
        def press(pad, *buttons, at_once=False):
            for b in buttons:
                if b == A and not at_once:
                    settle()
                tv.js(f"window.__press({pad}, {b})")
        add_pad = lambda i: tv.js(f"window.__addPad({i})")

    tv.wait_text("Press any button")
    for i in range(3):
        add_pad(i)
    if fake:
        time.sleep(2.5)               # the server looks for new controllers every 2 seconds
    press(1, A)                       # the first press only clears the title screen
    wait_for(lambda: tv.js("!document.querySelector('.title-screen')"), "title screen to go")
    tv.wait_text("Grab a controller", "Controller 3")
    assert "Ready" not in tv.text()   # that press didn't lock anyone in
    ok("title screen, then any button: three controllers in the role picker")

    assert tv.js("document.querySelectorAll('.pad-card.judge').length") == 1   # only the first starts on Judge
    press(0, A)                       # the first controller starts on Judge
    press(1, A)                       # Blue
    press(2, RIGHT, RIGHT, RIGHT, A)  # Purple (team 4)
    tv.wait_text("Judge: press Start to play")
    press(1, START)                   # a team can't close the picker
    assert "Grab a controller" in tv.text()
    press(0, START)
    wait_for(lambda: "Grab a controller" not in tv.text(), "picker to close")
    ok("judge + Blue + Purple locked in; only the judge's Start closes the picker")

    # The judge's cursor is on a difficulty; A makes a board.
    press(0, A)
    text = tv.wait_text("Purple", "Start the game", timeout=60)
    assert all(name.casefold() in text.casefold() for name in ("Blue", "Red", "Green", "Purple")), text
    ok("board made with four teams (Purple was picked, so Red and Green were added)")

    press(2, A, START, DOWN)          # team controllers can't touch setup
    assert "Start the game" in tv.text()
    press(0, A)                       # cursor starts on "Start the game"
    tv.wait_text("Final Peril")
    ok("judge started the game; team controllers did nothing during setup")

    # Open a clue: the judge's cursor is on a square.
    for _ in range(12):
        if tv.js("!!document.activeElement?.classList.contains('value')"):
            break
        press(0, UP)
    # A press right as the board appears does nothing (BOARD_PAUSE_MS in peril.js).
    press(0, A, at_once=True)
    time.sleep(0.3)
    assert tv.js("!document.querySelector('.jp-clue')"), "A right as the board appeared opened a clue"
    time.sleep(0.8)
    press(0, A)
    text = wait_for(lambda: tv.js("!!document.querySelector('.jp-clue')") and tv.text(), "a clue to open")
    if "Double Trouble" in text:
        print("    (hit a Double Trouble; skipping the buzz check)")
        return
    seen = lambda words: wait_for(lambda: words.lower() in tv.text().lower(), f"page to show {words!r}")
    seen("Buzzers open")
    press(0, X)                       # the judge doesn't buzz
    time.sleep(0.4)
    assert "buzzed" not in tv.text().lower()
    press(2, X)
    seen("Purple buzzed")
    ok("the judge can't buzz; Purple's controller buzzed in")

    press(0, A)                       # cursor on Reveal
    seen("Correct response")
    active = tv.js("document.activeElement?.textContent || ''")
    ok(f"judge revealed the answer; cursor now on: {active.strip()!r}")
    while "Right" not in tv.js("document.activeElement?.textContent || ''"):
        press(0, RIGHT)
    press(0, A)
    wait_for(lambda: tv.js("!document.querySelector('.jp-clue')"), "back to the board")
    ok("judge marked it right and the board came back")

    # The cheer plays over the board with the cursor on a square: an A press
    # then only ends the cheer, so no clue opens before the judge sees the board.
    assert tv.js("!!document.querySelector('.fx-layer .fx')"), "expected the cheer on screen"
    press(0, A, at_once=True)
    time.sleep(0.4)
    assert tv.js("!document.querySelector('.jp-clue')"), "an A during the cheer opened a clue"
    assert tv.js("!document.querySelector('.fx-layer .fx')"), "the cheer should be gone"
    ok("A during the cheer only ends it; no clue opens")

    # Final Peril by controller: wager with left/right, A moves on to Wrong/Right.
    def cursor():
        return (tv.js("document.activeElement?.textContent || ''") or "").strip()

    def move_to(label, *directions):
        for _ in range(20):
            if cursor().startswith(label):
                return
            for d in directions:
                press(0, d)
                if cursor().startswith(label):
                    return
        raise AssertionError(f"couldn't reach {label!r}; cursor on {cursor()!r}")

    move_to("Final Peril", DOWN, RIGHT)
    press(0, A)
    seen("Skip the")                  # the on-screen question (cursor starts on Cancel)
    press(0, DOWN, A)
    tv.wait_text("Each team writes a wager")
    press(0, A)                       # cursor on "Show the clue"
    seen("Write your answer")
    press(0, A)                       # Reveal
    seen("Correct response")
    # Purple has points from the clue above, so it can wager.
    tv.js("[...document.querySelectorAll('.jp-final-team input')].find((i) => Number(i.max) >= 200).focus()")
    press(0, RIGHT, RIGHT, RIGHT)     # empty -> $0 -> $100 -> $200
    assert tv.js("document.activeElement.value") == "200", tv.js("document.activeElement.value")
    press(0, A)
    assert cursor() == "Wrong", cursor()
    press(0, RIGHT, A)                # Right: +$200
    seen("scored")
    ok("Final Peril by controller: wager $200 with the d-pad, A on to Wrong/Right, scored")

    press(2, START)
    time.sleep(0.3)
    assert "Judge menu" not in tv.text()
    press(0, START)
    tv.wait_text("Judge menu", "Change controllers")
    assert "Quit" not in tv.text()    # no console launcher in this test, so no Quit
    press(0, B)
    wait_for(lambda: "Judge menu" not in tv.text(), "menu to close")
    ok("only the judge opens the menu; B closes it; no Quit without the console launcher")

    press(0, START)
    tv.wait_text("Judge menu", "New game")
    press(0, DOWN, A)                 # New game, then it asks first
    tv.wait_text("Start a new game?")
    press(0, DOWN, A)                 # past "Keep playing" to "New game"
    tv.wait_text("Press any button")  # the title screen, on a fresh board
    ok("judge menu: New game asks first, then starts a fresh board on the title screen")


if __name__ == "__main__":
    sys.exit(main())
