"""The short address, for typing: gamemaster.local/judge instead of http://192.168.1.23:8000/judge.

Only with GM_SHORT_NAME=gamemaster.local (batocera/launch.sh). The machine then answers to
that name on whatever network it's on, for as long as the server runs: avahi, which Batocera
already runs, tells the phones (mDNS). The server also listens on port 80, so there's no
number to type (__main__.py).

It's an extra. Some phones can't open .local names, so the codes to scan keep the address in
numbers, and if the name can't be had, the TV shows the numbers as before.
"""

from __future__ import annotations

import asyncio
import contextlib
import os

from .netinfo import lan_ip

WEB_PORT = 80            # what a browser uses when an address has no port
CHECK_SECONDS = 10.0     # how often to look for a new address (another Wi-Fi), or a name that was lost
SETTLE_SECONDS = 2.0     # a name that's taken, or no avahi at all, shows by then


def wanted() -> str | None:
    return os.environ.get("GM_SHORT_NAME") or None


class ShortName:
    def __init__(self, name: str):
        self.name = name
        self.url: str | None = None      # "http://gamemaster.local" while phones can use it
        self._at: str | None = None      # the address the name points to
        self._avahi: asyncio.subprocess.Process | None = None
        self._keeping: asyncio.Task | None = None

    def start(self) -> None:
        self._keeping = asyncio.create_task(self._keep())

    async def stop(self) -> None:
        if self._keeping:
            self._keeping.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._keeping
        await self._let_go()

    async def _keep(self) -> None:
        while True:
            here = lan_ip()
            if here != self._at or not self._avahi or self._avahi.returncode is not None:
                await self._let_go()
                if not here.startswith("127."):      # not on a network yet
                    await self._announce(here)
            await asyncio.sleep(CHECK_SECONDS)

    async def _announce(self, address: str) -> None:
        nowhere = asyncio.subprocess.DEVNULL
        try:
            self._avahi = await asyncio.create_subprocess_exec(
                "avahi-publish-address", "-R", self.name, address, stdin=nowhere, stdout=nowhere, stderr=nowhere)
        except OSError:                              # no avahi on this machine
            return
        self._at = address
        await asyncio.sleep(SETTLE_SECONDS)
        if self._avahi.returncode is None:
            self.url = f"http://{self.name}"

    async def _let_go(self) -> None:
        avahi, self._avahi, self._at, self.url = self._avahi, None, None, None
        if avahi and avahi.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                avahi.terminate()
            await avahi.wait()
