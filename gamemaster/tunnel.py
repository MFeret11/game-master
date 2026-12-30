"""Phones over the internet: the code on the TV then works on cell data, or on any Wi-Fi.

Only with GM_INTERNET=1, and with Cloudflare's program cloudflared on the machine. It connects
out to Cloudflare, which gives it a web address for as long as it runs; nothing changes on the
router. What comes in goes through the front door (front_door.py), never straight to the app.

It's an extra. The address is on the codes only while it really works: it's tried over and
over, and when it fails the codes go back to the address on the home Wi-Fi.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import socket
import urllib.request
from collections.abc import Awaitable, Callable

import uvicorn

from .front_door import ALIVE, FrontDoor

# What cloudflared says once it has an address (its errors name api.trycloudflare.com), and once it's connected.
ADDRESS = re.compile(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com")
CONNECTED = "Registered tunnel connection"
SETTLE_SECONDS = 4.0     # a new address isn't known everywhere at once, and asking too soon gets a "no" that sticks
CHECK_SECONDS = 10.0
TRY_SECONDS = 5.0        # no answer by then: it isn't working
MISSES = 2               # in a row, before the codes go back to the home Wi-Fi
RETRY_SECONDS = 20.0     # after cloudflared stops
MESSAGE_MAX = 10_000     # bytes, from a phone over the WebSocket


def wanted() -> bool:
    return os.environ.get("GM_INTERNET") == "1"


class _Quiet(uvicorn.Server):
    """A second server in the same program: the first one takes care of Ctrl+C."""

    def capture_signals(self):
        return contextlib.nullcontext()


def _gets_through(url: str) -> bool:
    try:
        ask = urllib.request.Request(url + ALIVE, headers={"User-Agent": "Game-Master"})
        with urllib.request.urlopen(ask, timeout=TRY_SECONDS) as answer:
            return answer.status == 200 and answer.read(10) == b"ok"
    except (OSError, ValueError):
        return False


class Tunnel:
    def __init__(self, changed: Callable[[], Awaitable[None]], note: Callable[[str], None]):
        self.url: str | None = None      # while it works
        self.turn = 0                    # goes up with every change, so the TV knows to draw its codes again
        self.door: FrontDoor | None = None
        self._changed, self._note = changed, note
        self._server: _Quiet | None = None
        self._tasks: list[asyncio.Task] = []
        self._program: asyncio.subprocess.Process | None = None

    def link(self, to: str) -> str | None:
        """The address for a code, or None while there's no way in from the internet."""
        return self.url and self.door and self.url + self.door.path(to)

    def start(self, app) -> None:
        self.door = FrontDoor(app)
        listening = socket.create_server(("127.0.0.1", 0))      # for cloudflared only, not for the Wi-Fi
        self._server = _Quiet(uvicorn.Config(self.door, log_level="warning", lifespan="off", proxy_headers=False,
                                             ws_max_size=MESSAGE_MAX, timeout_graceful_shutdown=1))
        self._tasks = [asyncio.create_task(self._server.serve(sockets=[listening])),
                       asyncio.create_task(self._keep(listening.getsockname()[1]))]

    async def stop(self) -> None:
        if not self._tasks:
            return
        serving, keeping = self._tasks
        keeping.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await keeping
        self._server.should_exit = True
        await serving

    async def _keep(self, port: int) -> None:
        while True:
            try:
                await self._run(port)
            except FileNotFoundError:
                return self._note("No way in from the internet: cloudflared isn't on this machine")
            finally:
                await self._let_go()
            await self._now(None)
            await asyncio.sleep(RETRY_SECONDS)

    async def _run(self, port: int) -> None:
        """From starting cloudflared until it stops."""
        self._program = await asyncio.create_subprocess_exec(
            os.environ.get("GM_CLOUDFLARED", "cloudflared"), "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}",
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        url, checking = None, None
        try:
            async for said in self._program.stderr:         # to the end: a full pipe would stop it
                words = said.decode(errors="replace")
                if not url and (found := ADDRESS.search(words)):
                    url = found[0]
                if url and not checking and CONNECTED in words:
                    checking = asyncio.create_task(self._check(url))
        finally:
            if checking:
                checking.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await checking

    async def _check(self, url: str) -> None:
        await asyncio.sleep(SETTLE_SECONDS)
        missed = 0
        while True:
            missed = 0 if await asyncio.to_thread(_gets_through, url) else missed + 1
            if not missed:
                await self._now(url)
            elif missed >= MISSES:
                await self._now(None)
            await asyncio.sleep(CHECK_SECONDS if self.url else SETTLE_SECONDS)

    async def _now(self, url: str | None) -> None:
        if url == self.url:
            return
        self.url, self.turn = url, self.turn + 1
        self._note("Phones can come in from the internet" if url else "No way in from the internet: the codes are for the home Wi-Fi")
        await self._changed()

    async def _let_go(self) -> None:
        program, self._program = self._program, None
        if program and program.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                program.terminate()
            await program.wait()
