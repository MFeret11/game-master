"""The running server: what every page and route shares (the database, the open screens, the
controllers) and the state that every screen is sent.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse

from . import night, party, peril, shelf, survey, team_names, tunnel
from .db import connect
from .gamepads import Gamepads
from .live import Hub
from .music import Music
from .netinfo import lan_ip, on_console
from .night import games_list, our_games
from .pages import static_version
from .paths import DATA, GAMES
from .peril import clues
from .problems import Problems
from .short_name import ShortName, wanted

STARTER = GAMES / "starter.yaml"
SHELF_STARTER = GAMES / "shelf.yaml"
ALL_IN_SECONDS = 3.0      # the TV says "All votes are in" for this long, then who won
HAND_OFF = "hand-off"   # in the quit file: step aside for a game, instead of closing (batocera/launch.sh)


class Server:
    def __init__(self, data_dir: str | Path | None = None, port: int | None = None):
        self.data_dir = Path(data_dir or os.environ.get("GM_DATA", DATA))
        self.port = port or int(os.environ.get("GM_PORT", "8000"))
        self.conn = connect(self.data_dir / "gamemaster.db")
        self.problems = Problems(self.data_dir)
        self.hub = Hub(self.problems)
        self.app_version = static_version()   # read once: an update means a restart
        self.on_tv: str | None = None   # "shelf", "night", "peril", "survey" or "roulette": the page the TV opened last
        self.away = False               # a game picked in the Cabinet has the TV, and the page waits behind it
        # On a games console (batocera/launch.sh) this file closes the browser and the server once it
        # appears, or makes them step aside for a game.
        self.quit_file = os.environ.get("GM_QUIT_FILE")
        # There too, the server reads the game controllers itself and sends them to the TV page
        # (gamepads.py), and turns the party's playlist up and down (music.py).
        self.pads = Gamepads(self._send_pads) if os.environ.get("GM_GAMEPADS") == "1" else None
        self.music = Music() if os.environ.get("GM_MUSIC") == "1" else None
        # And it can go by a name that's easier to type than its address (short_name.py).
        self.short_name = ShortName(name) if (name := wanted()) else None
        # And guests' phones can come in over the internet (tunnel.py). Off unless it's asked for.
        self.tunnel = tunnel.Tunnel(self._addresses_changed, self.problems.note) if tunnel.wanted() else None

        # The Household Quarrel questions, read once (a bad file stops the server with the reason).
        self.questions = survey.load_questions(self.data_dir)
        self.own_song = self.data_dir / "song.mp3"   # the group's "come sit down" song, if it has one
        self.games()                                 # checked now, for the same reason
        self.shelf_games = shelf.GamesList(self.data_dir, SHELF_STARTER)
        self._counting: dict[int, asyncio.Task] = {}   # matches whose winner is about to be announced
        self._clue_db = None
        self._clue_lock = asyncio.Lock()

    @contextlib.asynccontextmanager
    async def running(self, app):
        """What goes on for as long as the server is up."""
        if self.pads:
            self.pads.start()
        if self.short_name:
            self.short_name.start()
        if self.tunnel:
            self.tunnel.start(app)
        sweeping = asyncio.create_task(self.hub.sweep())
        # Sorting the clues takes a few seconds: do it now, not when the judge taps New game.
        warming = asyncio.create_task(self.clue_db()) if clues.is_ready(self.data_dir) else None
        self._count_votes_soon()                     # it stopped just before a winner was announced
        self.problems.note(f"Game Master started, phones go to {self.base_url()}")
        yield
        for task in (sweeping, *self._counting.values()):
            task.cancel()
        if self.tunnel:
            await self.tunnel.stop()
        if warming:
            with contextlib.suppress(Exception):
                await warming
        if self.pads:
            await self.pads.stop()
        if self.music:
            await self.music.stop()
        if self.short_name:
            await self.short_name.stop()
        self.problems.close()

    async def _send_pads(self, message: dict) -> None:
        # Not while the Cabinet's game is being played: the page waits behind it, and
        # would take the players' buttons for its own.
        if not self.away:
            await self.hub.broadcast(message)

    # What's going on -----------------------------------------------------------------

    def party_id(self) -> int:
        return party.current_party(self.conn)["id"]

    def games(self) -> list[dict]:
        """The night's games list, read again for each new night."""
        return games_list.read_file(games_list.own_or_starter(self.data_dir, STARTER))

    async def clue_db(self):
        """The quiz-show clues, opened on first use; that may download them first."""
        async with self._clue_lock:
            if self._clue_db is None:
                self._clue_db = await asyncio.to_thread(clues.open_clues, self.data_dir)
            return self._clue_db

    def state(self) -> dict:
        """What every screen is sent (static/types.d.ts, State)."""
        party_id = self.party_id()
        tonight = night.view(self.conn, party_id, self.own_song.exists())
        if tonight:
            tonight["opened"] = our_games.result(self.conn, party_id, tonight["opened"])
        return {**party.snapshot(self.conn, party_id), "on_tv": self.on_tv, "night": tonight,
                "shelf": shelf.view(self.conn, party_id, self.shelf_games.all(), self.shelf_games.problem),
                "peril": peril.view(self.conn, party_id), "survey": survey.view(self.conn, party_id)}

    async def changed(self) -> None:
        """Something changed: every screen redraws."""
        self._count_votes_soon()
        await self.hub.broadcast({"type": "state", "state": self.state()})

    def _count_votes_soon(self) -> None:
        """Every vote is in: who won stays here for a moment, so no phone can tell before the TV does."""
        for match in night.being_counted(self.conn, self.party_id()):
            if match not in self._counting:
                self._counting[match] = asyncio.create_task(self._count_votes(match))

    async def _count_votes(self, match: int) -> None:
        await asyncio.sleep(ALL_IN_SECONDS)
        del self._counting[match]
        with contextlib.suppress(party.ActionError):    # the last vote was taken back, or the night moved on
            night.act(self.conn, self.party_id(), "count_votes", match=match)
        await self.changed()

    async def put_on_tv(self, name: str) -> None:
        self.on_tv = name
        if name in team_names.OTHER:
            team_names.carry_over(self.conn, self.party_id(), name)
        await self.changed()

    # Addresses, and who's asking -------------------------------------------------------

    def typed_url(self) -> str:
        """The address to show people, short if there is a short one. The codes to scan use base_url: it works on every phone."""
        return (self.short_name and self.short_name.url) or self.base_url()

    async def _addresses_changed(self) -> None:
        await self.hub.broadcast({"type": "addresses"})

    def scan_url(self, to: str) -> str:
        """The address in a code. Guests can come in over the internet, while that works; the judge has to be at home."""
        pages = {"me": "/me", "buzz": "/buzz", "survey-buzz": "/buzz?game=survey", "judge": "/judge"}
        to = to if to in pages else "me"
        link = self.tunnel.link(to) if self.tunnel and to != "judge" else None
        return link or self.base_url() + pages[to]

    def base_url(self) -> str:
        return (os.environ.get("GM_PUBLIC_URL") or f"http://{lan_ip()}:{self.port}").rstrip("/")

    def can_quit(self, request: Request) -> bool:
        """Only the screen on the console itself may close the app or start a game, never a phone on the Wi-Fi."""
        return bool(self.quit_file) and on_console(request)


def refused(err: party.ActionError, status: int = 409) -> JSONResponse:
    return JSONResponse({"error": err.code, "message": err.message, **err.extra}, status)


def error(code: str, message: str, status: int) -> JSONResponse:
    return JSONResponse({"error": code, "message": message}, status)
