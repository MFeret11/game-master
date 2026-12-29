"""What the browser smoke tests share: a server on a spare port with a throwaway data
folder, and just enough of the Chrome DevTools Protocol to drive pages in headless Chromium.

The tests: smoke_night.py, smoke_survey.py and smoke_gamepad.py. They need Chromium (or
Chrome) installed, so they aren't part of `pytest`.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from contextlib import ExitStack
from itertools import count
from pathlib import Path

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parent.parent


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
    def __init__(self, port: int, data: Path):
        self.port, self.data, self.proc = port, data, None

    def start(self):
        env = {**os.environ, "GM_PORT": str(self.port), "GM_DATA": str(self.data)}
        self.proc = subprocess.Popen([sys.executable, "-m", "gamemaster"], cwd=ROOT, env=env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_for(lambda: urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/info"), "server up")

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

    def new_phone(self, url: str) -> "Phone":
        # Each phone gets its own browser context: separate storage, like separate devices.
        context = self.call("Target.createBrowserContext")["browserContextId"]
        target = self.call("Target.createTarget", url="about:blank", browserContextId=context)["targetId"]
        session = self.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
        self.call("Emulation.setDeviceMetricsOverride", session, width=390, height=844,
                  deviceScaleFactor=1, mobile=True)
        phone = Phone(self, session)
        phone.goto(url)
        return phone

    def close(self):
        try:
            self.stack.close()
        finally:
            self.proc.terminate()
            self.proc.wait(10)


class Phone:
    def __init__(self, browser: Browser, session: str):
        self.b, self.session = browser, session

    def js(self, expression: str):
        result = self.b.call("Runtime.evaluate", self.session, expression=expression,
                             awaitPromise=True, returnByValue=True)
        return result.get("result", {}).get("value")

    def goto(self, url: str):
        self.b.call("Page.navigate", self.session, url=url)

    def reload(self):
        self.b.call("Page.reload", self.session)

    def text(self) -> str:
        return self.js("document.body ? document.body.innerText : ''") or ""

    def wait_text(self, *needles: str, timeout: float = 20) -> str:
        # Case doesn't count: innerText comes back as displayed, and team names on the score signs are capitals.
        return wait_for(lambda: all(n.casefold() in self.text().casefold() for n in needles) and self.text(),
                        f"page to show {needles!r}", timeout)

    def tap(self, label: str):
        found = self.js(f"""(() => {{
            const b = [...document.querySelectorAll('button')].find(b => b.innerText.trim() === {json.dumps(label)});
            if (b) b.click();
            return !!b;
        }})()""")
        assert found, f"no button labelled {label!r}"
