"""The live side: one WebSocket per screen (static/shared/live.js is the other end).

The server sends a full snapshot on connect and after every change; screens just redraw.
So a refresh, a locked phone or a dropped Wi-Fi comes back exactly where it was.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from fastapi import WebSocket, WebSocketDisconnect

from . import peril, survey
from .netinfo import on_console
from .party import ActionError
from .problems import Problems

if TYPE_CHECKING:
    from .server import Server

QUIET_SECONDS = 25.0    # a phone page pings every 10 s: quiet for this long, and it's asleep or gone
SWEEP_SECONDS = 5.0     # how often to look for phones that went quiet
GUESTS = ("ping", "sync", "buzz", "buzzer")   # all that a phone from the internet can say (front_door.py)
SEND_SECONDS = 2.0      # a screen that takes longer than this to take a message has gone


@dataclass(eq=False)
class Screen:
    ws: WebSocket
    page: str                               # its address, like "/buzz"
    judge: bool = False                     # the judge's phone
    since: float = field(default_factory=time.monotonic)
    heard: float = field(default_factory=time.monotonic)   # its last message
    buzzer: tuple[str, int] | None = None   # a phone buzzer: (game, team), e.g. ("survey", 2)


@dataclass
class Hub:
    """Every open screen, so a change can be sent to all of them."""

    problems: Problems
    screens: set[Screen] = field(default_factory=set)
    closing: set[asyncio.Task] = field(default_factory=set)
    told: dict | None = None                # the last phones() every screen was sent
    changing_judge: bool = False            # the last judge was let go, and nobody has taken over yet

    async def send(self, screen: Screen, message: dict) -> bool:
        # A phone that left the Wi-Fi without closing its page stops taking messages.
        # Waiting on it would hold up the judge's action, so it is let go instead
        # (if it is only slow, it sees the close and connects again).
        try:
            await asyncio.wait_for(screen.ws.send_text(json.dumps(message)), SEND_SECONDS)
            return True
        except TimeoutError:
            self.screens.discard(screen)
            self.problems.note(f"{screen.page} stopped taking messages, let go", screen.ws)
            closing = asyncio.create_task(self._close(screen))
            self.closing.add(closing)            # keeps the task alive until it is done
            closing.add_done_callback(self.closing.discard)
            return False
        except Exception:
            self.screens.discard(screen)
            return False

    async def _close(self, screen: Screen) -> None:
        with contextlib.suppress(Exception):
            await asyncio.wait_for(screen.ws.close(code=1011), SEND_SECONDS)

    async def broadcast(self, message: dict) -> None:
        await asyncio.gather(*(self.send(s, message) for s in list(self.screens)))

    async def broadcast_phones(self) -> None:
        self.told = self.phones()
        await self.broadcast(self.told)

    async def sweep(self) -> None:
        """Notice phones that fell asleep: their connection can stay open long after the page stops."""
        while True:
            await asyncio.sleep(SWEEP_SECONDS)
            if self.phones() != self.told:
                await self.broadcast_phones()

    def phones(self) -> dict:
        """The phones that are on: judges, and buzzers per team: {"judges": 1, "peril": {"1": 2}, ...}."""
        counts: dict[str, dict[str, int]] = {"peril": {}, "survey": {}}
        awake = [s for s in self.screens if time.monotonic() - s.heard < QUIET_SECONDS]
        for s in awake:
            if s.buzzer:
                game, team = s.buzzer
                counts[game][str(team)] = counts[game].get(str(team), 0) + 1
        return {"type": "phones", "judges": sum(s.judge for s in awake), "changing_judge": self.changing_judge, **counts}

    async def change_judge(self) -> None:
        """Let the judge's phone go, so the TV shows the judge's code for someone else to scan."""
        for screen in [s for s in self.screens if s.judge]:
            screen.judge = False
            await self.send(screen, {"type": "judge_changed"})
        self.changing_judge = True
        await self.broadcast_phones()


async def serve(ws: WebSocket, server: Server) -> None:
    """One screen, from the moment it connects until it's gone."""
    await ws.accept()
    hub = server.hub
    screen = Screen(ws, ws.query_params.get("page", "?"))
    hub.screens.add(screen)
    hub.problems.note(f"{screen.page} connected", ws)
    await hub.send(screen, {"type": "hello", "app": server.app_version})
    await hub.send(screen, {"type": "state", "state": server.state()})
    if server.pads and not server.away:
        await hub.send(screen, server.pads.snapshot())
    await hub.send(screen, hub.phones())
    try:
        while True:
            message = json.loads(await ws.receive_text())
            quiet, screen.heard = time.monotonic() - screen.heard, time.monotonic()
            if quiet > QUIET_SECONDS and (screen.judge or screen.buzzer):
                await hub.broadcast_phones()   # it's back: say so now, not at the next sweep
            await _heard(message, screen, server)
    except (WebSocketDisconnect, json.JSONDecodeError, RuntimeError) as err:
        why = f"code {err.code}" if isinstance(err, WebSocketDisconnect) else repr(err)
        now = time.monotonic()
        hub.problems.note(f"{screen.page} left ({why}) after {now - screen.since:.0f} s, last heard {now - screen.heard:.0f} s ago", ws)
    finally:
        hub.screens.discard(screen)
        if screen.buzzer or screen.judge:
            await hub.broadcast_phones()


async def _heard(message: dict, screen: Screen, server: Server) -> None:
    """One message from a screen."""
    hub, kind = server.hub, message.get("type")
    if screen.ws.scope.get("outside") and kind not in GUESTS:
        return
    if kind == "ping":
        await hub.send(screen, {"type": "pong"})
    elif kind == "sync":
        await hub.send(screen, {"type": "state", "state": server.state()})
    elif kind == "buzz":
        # Over the open socket, not HTTP: the fastest path from a phone.
        game = survey if message.get("game") == "survey" else peril
        with contextlib.suppress(ActionError):
            if game.buzz(server.conn, server.party_id(), message.get("team")):
                await server.changed()
    elif kind == "buzzer":
        # A phone buzzer picked a team (or let go of one): the TV shows who's in.
        game, team = message.get("game"), message.get("team")
        screen.buzzer = (game, team) if game in ("peril", "survey") and isinstance(team, int) else None
        await hub.broadcast_phones()
    elif kind == "judge":
        screen.judge = True   # the TV shows the judge is here, and offers the code again if they drop
        hub.changing_judge = False
        await hub.broadcast_phones()
    elif kind == "change_judge":
        await hub.change_judge()
    elif kind == "music":
        # The TV says how loud the playlist should be; only the console's own screen may.
        if server.music and on_console(screen.ws):
            server.music.fade_to(int(message.get("level") or 0))
