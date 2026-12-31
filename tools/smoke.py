"""What the browser tests and the art tools share: a server on a spare port with a throwaway
data folder, and just enough of the Chrome DevTools Protocol to drive pages in headless Chromium.

The tests: smoke_shelf.py, smoke_internet.py, smoke_survey.py, smoke_gamepad.py and smoke_cabinet.py. They need
Chromium (or Chrome) installed, so they aren't part of `pytest`.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import ExitStack, contextmanager
from itertools import count
from pathlib import Path

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parent.parent
STEP_PAUSE = 0.65   # the judge's and the tablet's buttons ignore taps just after a step (STEP_PAUSE_MS in their pages)

# Collects JavaScript errors on every page: see Page.errors().
CATCH_ERRORS = ("window.__errors = [];"
                "addEventListener('error', (e) => __errors.push(String(e.message)));"
                "addEventListener('unhandledrejection', (e) => __errors.push(String(e.reason)));")

# Replaces navigator.getGamepads with controllers the test can press (Page.fake_pads()).
FAKE_PADS = """
window.__pads = [];
window.__addPad = (i) => {
  const pad = { index: i, id: 'Fake pad ' + i, connected: true, axes: [0, 0, 0, 0],
                buttons: Array.from({ length: 17 }, () => ({ pressed: false, value: 0 })) };
  window.__pads[i] = pad;
  const e = new Event('gamepadconnected'); e.gamepad = pad; window.dispatchEvent(e);
};
// Hold the button until the page has drawn two frames (it reads the pads once a frame),
// so a slow machine can't miss a quick press.
const frames = (n) => new Promise((go) => { const f = () => (--n ? requestAnimationFrame(f) : go()); requestAnimationFrame(f); });
window.__removePad = (i) => {
  const e = new Event('gamepaddisconnected'); e.gamepad = window.__pads[i];
  window.__pads[i] = null; window.dispatchEvent(e);
};
window.__press = async (i, b) => {
  window.__pads[i].buttons[b].pressed = true;
  await Promise.all([frames(2), new Promise((go) => setTimeout(go, 80))]);
  window.__pads[i].buttons[b].pressed = false;
  await Promise.all([frames(2), new Promise((go) => setTimeout(go, 80))]);
};
navigator.getGamepads = () => window.__pads.slice();
"""


def ok(text: str) -> None:
    print(f"ok  {text}")


def find_chromium(path: str | None = None) -> str:
    """The browser to use: the one asked for, or the first one installed."""
    names = ("chromium", "chromium-browser", "google-chrome")
    found = path or next((name for name in names if shutil.which(name)), None)
    if not found:
        raise SystemExit("Chromium not found. Give its path as the last argument.")
    return found


def options(args: list[str]) -> tuple[Path | None, str]:
    """What every browser test takes: [--shots folder] [path/to/chromium]."""
    args, shots = list(args), None
    if "--shots" in args:
        at = args.index("--shots")
        shots = Path(args[at + 1])
        shots.mkdir(parents=True, exist_ok=True)
        del args[at:at + 2]
    return shots, find_chromium(args[0] if args else None)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(fn, what: str, timeout: float = 20):
    end = time.time() + timeout
    while time.time() < end:
        try:
            value = fn()
            if value:
                return value
        except Exception:
            pass
        time.sleep(0.2)
    raise AssertionError(f"timed out waiting for: {what}")


class Server:
    """The app. settings: more GM_... environment variables; command: how to start it, if not the usual way."""

    def __init__(self, port: int, data: Path, settings: dict[str, str] | None = None, command: list[str] | None = None):
        self.port, self.data, self.proc = port, data, None
        self.base = f"http://127.0.0.1:{port}"
        self.settings, self.command = settings or {}, command or ["-m", "gamemaster"]

    def start(self):
        env = {**os.environ, "GM_PORT": str(self.port), "GM_DATA": str(self.data), **self.settings}
        self.proc = subprocess.Popen([sys.executable, *self.command], cwd=ROOT, env=env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_for(lambda: urllib.request.urlopen(f"{self.base}/api/info"), "server up")

    def stop(self):
        if self.proc:
            self.proc.terminate()
            self.proc.wait(10)
            self.proc = None


class Browser:
    """Just enough of the Chrome DevTools Protocol to drive a page."""

    def __init__(self, chromium: str, port: int, workdir: Path):
        self.proc = subprocess.Popen(
            [chromium, "--headless=new", "--no-first-run", "--disable-gpu",
             f"--remote-debugging-port={port}", f"--user-data-dir={workdir / 'profile'}", "about:blank"],
            env={**os.environ, "TMPDIR": str(workdir)},
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        info = wait_for(lambda: json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version")),
                        "chromium up")
        self.stack = ExitStack()
        self.ws = self.stack.enter_context(connect(info["webSocketDebuggerUrl"], max_size=None))
        self.ids = count(1)

    def call(self, method, session=None, **params):
        msg_id = next(self.ids)
        msg = {"id": msg_id, "method": method, "params": params}
        if session:
            msg["sessionId"] = session
        self.ws.send(json.dumps(msg))
        while True:
            reply = json.loads(self.ws.recv())
            if reply.get("id") == msg_id:
                if "error" in reply:
                    raise RuntimeError(f"{method}: {reply['error']}")
                return reply.get("result", {})

    def close(self):
        try:
            self.stack.close()
        finally:
            self.proc.terminate()
            self.proc.wait(10)


@contextmanager
def running(server: Server, chromium: str, folder: Path):
    """The server, and a browser to look at it. Both stop at the end, also after an error."""
    try:
        server.start()
        browser = Browser(chromium, free_port(), folder)
        try:
            yield browser
        finally:
            browser.close()
    finally:
        server.stop()


@contextmanager
def app_and_browser(chromium: str | None = None):
    """A server with nothing in its data folder yet, and a browser: (server, browser)."""
    with tempfile.TemporaryDirectory(prefix="gm-", ignore_cleanup_errors=True) as tmp:
        server = Server(free_port(), Path(tmp) / "data")
        with running(server, find_chromium(chromium), Path(tmp)) as browser:
            yield server, browser


class Page:
    """One screen: a TV, a tablet or a phone, with its own storage, like a separate device."""

    def __init__(self, browser: Browser, url: str, width: int = 390, height: int = 844, mobile: bool = True,
                 fake_pads: bool = False):
        self.b = browser
        self.context = browser.call("Target.createBrowserContext")["browserContextId"]
        self.target = browser.call("Target.createTarget", url="about:blank", browserContextId=self.context)["targetId"]
        self.session = browser.call("Target.attachToTarget", targetId=self.target, flatten=True)["sessionId"]
        self.resize(width, height, mobile)
        browser.call("Page.enable", self.session)
        for script in (CATCH_ERRORS, *([FAKE_PADS] if fake_pads else [])):
            browser.call("Page.addScriptToEvaluateOnNewDocument", self.session, source=script)
        self.goto(url)

    def close(self) -> None:
        """Close this screen and throw away its storage. Each open one holds a tab's worth of memory,
        and the Pi shares its memory with Home Assistant: close a screen as soon as you're done with it."""
        self.b.call("Target.closeTarget", targetId=self.target)
        self.b.call("Target.disposeBrowserContext", browserContextId=self.context)

    def resize(self, width: int, height: int, mobile: bool = False) -> None:
        self.b.call("Emulation.setDeviceMetricsOverride", self.session, width=width, height=height,
                    deviceScaleFactor=1, mobile=mobile)

    def goto(self, url: str) -> None:
        self.b.call("Page.navigate", self.session, url=url)

    def reload(self) -> None:
        self.b.call("Page.reload", self.session)

    def js(self, expression: str):
        result = self.b.call("Runtime.evaluate", self.session, expression=expression,
                             awaitPromise=True, returnByValue=True)
        return result.get("result", {}).get("value")

    def text(self) -> str:
        return self.js("document.body ? document.body.innerText : ''") or ""

    def wait_text(self, *needles: str, timeout: float = 15) -> None:
        # Case doesn't count: innerText comes back as displayed, and some headings are uppercase.
        wait_for(lambda: all(n.casefold() in self.text().casefold() for n in needles), f"{needles} on screen", timeout)

    def click(self, element: str) -> None:
        """Click what this JavaScript expression finds, the way a finger does: a page that counts
        touches (the tablet goes back to its main screen when nobody has touched it) sees one."""
        self.js(f"((el) => {{ el.dispatchEvent(new PointerEvent('pointerdown', {{ bubbles: true }})); el.click(); }})({element})")

    def tap(self, label: str, exact: bool = False) -> None:
        """Click the first enabled button whose text starts with (or is) label, once it's there.
        One of the judge's that shows the room an answer is held."""
        test = "t === l" if exact else "t.startsWith(l)"
        find = (f"(() => {{ const l = {json.dumps(label)}; return [...document.querySelectorAll('button')]"
                f".find((b) => {{ const t = b.innerText.trim(); return !b.disabled && {test}; }}); }})()")
        wait_for(lambda: self.js(f"Boolean({find})"), f"button {label!r}")
        wait_for(lambda: self.js("!document.querySelector('.fx-layer .fx')"), "the takeover to end")
        time.sleep(STEP_PAUSE)
        if self.js(f"Boolean({find}?.dataset.hold)"):
            self.hold(find)
        else:
            self.click(find)

    def hold(self, element: str, seconds: float = 0.7) -> None:
        """Press and hold what a JavaScript expression finds (the judge's holding.js wants half a second)."""
        self.js(f"void {element}.dispatchEvent(new PointerEvent('pointerdown', {{ bubbles: true }}))")
        time.sleep(seconds)
        self.js("void document.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }))")

    def key(self, key: str, hold: float = 0) -> None:
        """Press a key, and let go after hold seconds."""
        for kind in ("keydown", "keyup"):
            self.js(f"void document.dispatchEvent(new KeyboardEvent('{kind}', {{ key: {json.dumps(key)}, bubbles: true }}))")
            if kind == "keydown" and hold:
                time.sleep(hold)

    def press(self, pad: int, button: int) -> None:
        """Press and let go of a button on a fake controller (a page opened with fake_pads)."""
        self.js(f"window.__press({pad}, {button})")

    def picture(self) -> bytes:
        return base64.b64decode(self.b.call("Page.captureScreenshot", self.session, format="png")["data"])

    def errors(self) -> list:
        return self.js("window.__errors || []") or []
