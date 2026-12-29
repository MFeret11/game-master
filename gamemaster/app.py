"""The web server: pages, a small HTTP API, and one WebSocket per screen.

Screens connect to /ws. The server sends a full snapshot on connect and after
every change; screens just redraw. So a refresh, a locked phone or a dropped
Wi-Fi comes back exactly where it was.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import segno
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import clues, library, night, night_games, party, peril, roulette, survey, team_names
from .db import connect
from .gamepads import Gamepads
from .music import Music
from .netinfo import lan_ip

ROOT = Path(__file__).resolve().parent.parent
QUIET_SECONDS = 25.0    # a phone page pings every 10 s: quiet for this long, and it's asleep or gone
SWEEP_SECONDS = 5.0     # how often to look for phones that went quiet
SEND_SECONDS = 2.0      # a screen that takes longer than this to take a message has gone
HAND_OFF = "hand-off"   # in the quit file: step aside for a game, instead of closing (batocera/launch.sh)
STATIC = ROOT / "static"
STARTER = ROOT / "games" / "starter.yaml"


def static_version() -> str:
    """Changes whenever any file in static/ changes (an update to the app)."""
    newest = max(f.stat().st_mtime_ns for f in STATIC.rglob("*") if f.is_file())
    return format(newest, "x")


def html_page(name: str, version: str) -> HTMLResponse:
    """A page, with ?v=version on its stylesheet and script, so a phone that kept
    last version's copies has to fetch the new ones (a normal reload doesn't
    re-check them)."""
    html = (STATIC / name).read_text(encoding="utf-8")
    html = re.sub(r'((?:href|src)="/static/[^"?]+\.(?:css|js))"', rf'\1?v={version}"', html)
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


@dataclass(eq=False)
class Screen:
    ws: WebSocket
    judge: bool = False                     # the judge's phone
    heard: float = field(default_factory=time.monotonic)   # its last message
    buzzer: tuple[str, int] | None = None   # a phone buzzer: (game, team), e.g. ("survey", 2)


@dataclass
class Hub:
    """Every open screen, so a change can be sent to all of them."""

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


class RoulettePlay(BaseModel):
    category: int   # index into the roulette's categories
    game: int       # index into that category's games
    version: int | None = None   # for a series: which of its games
    format: str | None = None    # the challenge it was picked for (roulette.FORMATS)


class NightBody(BaseModel):
    action: str
    at: int | None = None            # the step of the night it was tapped on (night.py)
    player: int | None = None        # an index into the night's players
    match: int | None = None         # an index into the wave's matches
    side: int | None = None          # an index into a match's or a group game's sides
    team: int | None = None          # an index into the night's teams
    count: int | None = None         # how many teams, or rounds
    name: str | None = None          # a player's, a team's or a game's
    rule: str | None = None          # for add_game, like the next three
    play: list[str] | None = None
    judged: bool | None = None
    group: bool | None = None


class PerilBody(BaseModel):
    action: str
    col: int | None = None
    clue_id: int | None = None
    team: int | None = None          # a team's number (1 to 6)
    teams: list[int] = []            # for pick_teams: the teams the controllers picked
    drop_empty: bool = False         # for pick_teams: teams nobody picked go
    name: str | None = None          # a team name, for add_team and rename_team
    right: bool | None = None
    wager: int | None = None
    amount: int | None = None        # for fix_score
    fresh_names: bool = False        # for new: the teams start over with their colors' names
    difficulty: str | None = None
    on: bool | None = None           # for double_troubles


class SurveyBody(BaseModel):
    action: str
    team: int | None = None          # 1 or 2
    name: str | None = None          # a team name, for rename_team
    rank: int | None = None          # an answer on the board, 1 is the top one
    rounds: int | None = None
    amount: int | None = None        # for fix_score
    fresh_names: bool = False        # for new: the teams start over with their colors' names


def create_app(data_dir: str | Path | None = None, port: int | None = None) -> FastAPI:
    data_dir = Path(data_dir or os.environ.get("GM_DATA", ROOT / "data"))
    port = port or int(os.environ.get("GM_PORT", "8000"))
    conn = connect(data_dir / "gamemaster.db")
    hub = Hub()
    version = static_version()   # read once: an update means a restart
    clue_db: dict = {}               # opened on first use; may download the clues first
    clue_lock = asyncio.Lock()
    # The Household Quarrel questions, read once (a bad file stops the server with the reason).
    question_bank = survey.load_questions(data_dir)
    # The night's games list. Read again for each new night; checked now for the same reason.
    games_list = lambda: library.read_file(library.own_or_starter(data_dir, STARTER))
    games_list()
    own_song = data_dir / "song.mp3"   # the group's "come sit down" song, if it has one

    # On a console (batocera/launch.sh sets GM_GAMEPADS=1) the server reads the
    # game controllers itself and sends them to the TV page; see gamepads.py.
    # Not while the Cabinet's game is being played: the page waits behind it, and
    # would take the players' buttons for its own.
    async def send_pads(message: dict) -> None:
        if not app.state.away:
            await hub.broadcast(message)

    pads = Gamepads(send_pads) if os.environ.get("GM_GAMEPADS") == "1" else None
    music = Music() if os.environ.get("GM_MUSIC") == "1" else None

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        if pads:
            pads.start()
        sweeping = asyncio.create_task(hub.sweep())
        # Sorting the clues takes a few seconds: do it now, not when the judge taps New game.
        warming = asyncio.create_task(clue_conn()) if clues.is_ready(data_dir) else None
        yield
        sweeping.cancel()
        if warming:
            with contextlib.suppress(Exception):
                await warming
        if pads:
            await pads.stop()
        if music:
            await music.stop()

    app = FastAPI(title="Game Master", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.conn = conn
    app.state.hub = hub
    app.state.on_tv = None   # "night", "peril", "survey" or "roulette": the page the TV opened last
    app.state.away = False   # a game picked in the Cabinet has the TV, and the page waits behind it

    def the_party():
        return party.current_party(conn)

    def base_url() -> str:
        return (os.environ.get("GM_PUBLIC_URL") or f"http://{lan_ip()}:{port}").rstrip("/")

    def night_view(party_id: int) -> dict | None:
        now = night.view(conn, party_id, own_song.exists())
        return now and {**now, "opened": night_games.result(conn, party_id, now["opened"])}

    def state() -> dict:
        party_id = the_party()["id"]
        return {**party.snapshot(conn, party_id), "on_tv": app.state.on_tv, "night": night_view(party_id),
                "peril": peril.view(conn, party_id), "survey": survey.view(conn, party_id)}

    async def put_on_tv(name: str) -> None:
        app.state.on_tv = name
        if name in team_names.OTHER:
            team_names.carry_over(conn, the_party()["id"], name)
        await changed()

    async def changed() -> None:
        await hub.broadcast({"type": "state", "state": state()})

    async def clue_conn():
        async with clue_lock:
            if "conn" not in clue_db:
                clue_db["conn"] = await asyncio.to_thread(clues.open_clues, data_dir)
            return clue_db["conn"]

    # Everything that reads the database is `async def`, so it runs on the event
    # loop one at a time. A plain `def` would run on a worker thread, alongside an
    # action using the same SQLite connection, and could read half a transaction.

    def refused(err: party.ActionError, status: int = 409) -> JSONResponse:
        return JSONResponse({"error": err.code, "message": err.message, **err.extra}, status)

    # Pages ------------------------------------------------------------------

    @app.get("/", include_in_schema=False)
    def remote_page():   # the tablet by the TV, and any phone
        return html_page("remote.html", version)

    @app.get("/tv", include_in_schema=False)
    async def tv_page():
        if not night.current(conn, the_party()["id"]):
            night.start_new(conn, the_party()["id"], games_list())
        await put_on_tv("night")
        return html_page("tv.html", version)

    # Opening a game on the TV also turns the judge's phone to it.
    @app.get("/peril", include_in_schema=False)
    async def peril_page():
        await put_on_tv("peril")
        return html_page("peril.html", version)

    @app.get("/survey", include_in_schema=False)
    async def survey_page():
        await put_on_tv("survey")
        return html_page("survey.html", version)

    @app.get("/roulette", include_in_schema=False)
    async def roulette_page():
        await put_on_tv("roulette")
        return html_page("roulette.html", version)

    @app.get("/judge", include_in_schema=False)
    def judge_page():
        return html_page("judge.html", version)

    @app.get("/card", include_in_schema=False)
    def old_judge_page():   # the judge's address before both games shared one page
        return RedirectResponse("/judge")

    @app.get("/buzz", include_in_schema=False)
    def buzz_page():
        return html_page("buzz.html", version)

    @app.get("/qr.svg", include_in_schema=False)
    async def qr_code(to: str = "join"):
        # Made locally, no web service.
        url = {"buzz": f"{base_url()}/buzz", "survey-buzz": f"{base_url()}/buzz?game=survey",
               "judge": f"{base_url()}/judge"}.get(to) or f"{base_url()}/"
        buf = io.BytesIO()
        segno.make(url, error="m").save(buf, kind="svg", scale=10, border=2, dark="#000", light="#fff")
        return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})

    # API ------------------------------------------------------------------------

    @app.get("/api/info")
    async def info(request: Request):
        return {"join_url": f"{base_url()}/", "buzz_url": f"{base_url()}/buzz",
                "judge_url": f"{base_url()}/judge",
                "survey_buzz_url": f"{base_url()}/buzz?game=survey",
                "can_quit": can_quit(request)}

    # Quit: on a games console (batocera/) the launcher sets GM_QUIT_FILE and
    # closes the browser and server once that file appears. Only the screen on
    # the machine itself may quit, never a phone on the Wi-Fi.
    quit_file = os.environ.get("GM_QUIT_FILE")

    def can_quit(request: Request) -> bool:
        return bool(quit_file) and request.client is not None and request.client.host in ("127.0.0.1", "::1")

    @app.post("/api/quit")
    def quit_app(request: Request):
        if not can_quit(request):
            return JSONResponse({"error": "no_quit", "message": "Quit only works on the TV."}, 403)
        Path(quit_file).touch()
        return {"ok": True}

    # Cabinet of Challenge: the console's challenge games (GM_CHALLENGES), and a
    # hand-off to batocera/gm-chain (GM_CHAIN) to play one. Like Quit, only the
    # screen on the console itself may start a game.
    def roulette_games() -> list[roulette.Category]:
        return roulette.load(os.environ.get("GM_CHALLENGES"))

    @app.get("/api/roulette")
    def roulette_list(request: Request):
        games = roulette_games()
        roulette.settle_play(data_dir, games)   # the last game handed off: did it start?
        return {"categories": roulette.as_json(games, roulette.load_played(data_dir)),
                "last_category": roulette.last_category(data_dir),
                "can_play": bool(os.environ.get("GM_CHAIN")) and can_quit(request)}

    def roulette_item(category: int, game: int | None, version: int | None):
        """A category, a game in it, or one of a series' games; None if there isn't one."""
        cats = roulette_games()
        try:
            item = cats[category] if game is None else cats[category].games[game]
            return item if version is None else item.versions[version]
        except (IndexError, AttributeError):
            return None

    def picture(path):
        if path is None:
            return JSONResponse({"error": "no_image"}, 404)
        return FileResponse(path, media_type=roulette.IMAGE_TYPES[path.suffix.lower()])

    @app.get("/api/roulette/image/{category}")
    @app.get("/api/roulette/image/{category}/{game}")
    @app.get("/api/roulette/image/{category}/{game}/{version}")
    def roulette_image(category: int, game: int | None = None, version: int | None = None):
        item = roulette_item(category, game, version)
        return picture(item.image if item else None)

    @app.get("/api/roulette/box/{category}/{game}")
    @app.get("/api/roulette/box/{category}/{game}/{version}")
    def roulette_box(category: int, game: int, version: int | None = None):
        item = roulette_item(category, game, version)
        return picture(getattr(item, "box", None))

    @app.get("/api/roulette/logo/{system}")
    def roulette_logo(system: str):
        logo = roulette.logo_path(system)   # only consoles in roulette.CONSOLES
        if logo is None:
            return JSONResponse({"error": "no_logo"}, 404)
        return FileResponse(logo, media_type="image/svg+xml")

    @app.post("/api/roulette/play")
    def roulette_play(body: RoulettePlay, request: Request):
        chain = os.environ.get("GM_CHAIN")
        if not chain or not can_quit(request):
            return JSONResponse({"error": "no_play", "message": "Games start only from the console."}, 403)
        cats = roulette_games()
        try:
            category = cats[body.category]
            game = category.games[body.game]
            picked = game.versions[body.version] if game.versions else game
        except (IndexError, TypeError):   # TypeError: a series with no version picked
            return JSONResponse({"error": "no_game", "message": "That game is gone."}, 404)
        # The last game may still be shutting down, out of sight, and this one can only start after it.
        waiting = os.environ.get("GM_WAITING_FILE")
        if app.state.away or (waiting and Path(waiting).exists()):
            return JSONResponse({"error": "one_moment", "message": "One moment…"}, 409)
        fmt = body.format if body.format in roulette.FORMATS else None
        started = roulette.begin_play(data_dir, category, game, picked, fmt)   # crossed off once it starts
        roulette.start_game(chain, picked, os.environ.get("GM_RETURN_ROM"), started)
        app.state.away = True
        # The launcher steps aside for the game, and leaves this server and the page running behind it.
        Path(quit_file).write_text(HAND_OFF)
        return {"ok": True, "name": picked.name}

    @app.post("/api/roulette/back")
    async def roulette_back(request: Request, here: bool = False):
        """From gm-chain and launch.sh. here: the game's window has closed, and the page is on
        the TV again. Otherwise the game has the TV: the page starts over behind it."""
        if not can_quit(request):
            return JSONResponse({"error": "no_back", "message": "Only the console can say so."}, 403)
        app.state.away = not here
        if here:
            await hub.broadcast({"type": "here"})
            if pads:
                await hub.broadcast(pads.snapshot())
        else:
            await hub.broadcast({"type": "get_ready"})
        return {"ok": True}

    @app.post("/api/roulette/hold")
    async def roulette_hold(request: Request, on: bool = False):
        """From gm-chain, while the console's menu runs underneath: only the page hears the controllers."""
        if not can_quit(request):
            return JSONResponse({"error": "no_hold", "message": "Only the console can say so."}, 403)
        if pads:
            pads.hold(on)
        return {"ok": True}

    @app.post("/api/roulette/reset")
    def roulette_reset(request: Request):
        if request.client is None or request.client.host not in ("127.0.0.1", "::1"):
            return JSONResponse({"error": "no_reset", "message": "Only the console can start fresh."}, 403)
        roulette.reset_played(data_dir)
        return {"ok": True}

    @app.get("/api/peril/clues")
    def clues_ready():
        return {"ready": clues.is_ready(data_dir)}

    @app.post("/api/peril")
    async def peril_action(body: PerilBody):
        """Every Peril control goes through here, almost all from the judge's phone (SPEC §6.3)."""
        party_id = the_party()["id"]
        b = body
        try:
            needs_clues = b.action in ("new", "reroll", "difficulty", "final")
            db = await clue_conn() if needs_clues else None
            actions = {
                "new": lambda: peril.new_game(conn, db, party_id, b.difficulty or peril.DEFAULT_DIFFICULTY, b.fresh_names),
                "difficulty": lambda: peril.set_difficulty(conn, db, party_id, b.difficulty),
                "add_team": lambda: peril.add_team(conn, party_id, b.name),
                # A phone buzzer counts as picking its team too.
                "pick_teams": lambda: peril.pick_teams(
                    conn, party_id, b.teams + [int(t) for t in hub.phones()["peril"]], b.drop_empty),
                "remove_team": lambda: peril.remove_team(conn, party_id, b.team),
                "rename_team": lambda: peril.rename_team(conn, party_id, b.team, b.name),
                "reroll": lambda: peril.reroll(conn, db, party_id, b.col),
                "start": lambda: peril.start(conn, party_id),
                "picker": lambda: peril.set_picker(conn, party_id, b.team),
                "open": lambda: peril.open_clue(conn, party_id, b.clue_id),
                "buzz": lambda: peril.buzz(conn, party_id, b.team),
                "dd_wager": lambda: peril.double_trouble_wager(conn, party_id, b.team, b.wager),
                "open_buzzers": lambda: peril.open_buzzers(conn, party_id),
                "judge_buzz": lambda: peril.buzz(conn, party_id, b.team, by_judge=True),
                "reveal": lambda: peril.reveal(conn, party_id),
                "judge": lambda: peril.judge(conn, party_id, bool(b.right)),
                "skip": lambda: peril.skip(conn, party_id),
                "board": lambda: peril.back_to_board(conn, party_id),
                "undo": lambda: peril.undo(conn, party_id),
                "fix_score": lambda: peril.fix_score(conn, party_id, b.team, b.amount),
                "double_troubles": lambda: peril.set_double_troubles(conn, party_id, bool(b.on)),
                "finish": lambda: peril.finish(conn, party_id),
                "final": lambda: peril.start_final(conn, db, party_id),
                "final_clue": lambda: peril.show_final_clue(conn, party_id),
                "final_reveal": lambda: peril.reveal_final(conn, party_id),
                "final_score": lambda: peril.score_final(conn, party_id, b.team, b.wager, bool(b.right)),
            }
            if b.action not in actions:
                return JSONResponse({"error": "bad_action", "message": f"Unknown action {b.action}."}, 400)
            actions[b.action]()
        except clues.CluesMissing as err:
            return JSONResponse({"error": "no_clues", "message": str(err)}, 503)
        except party.ActionError as err:
            return refused(err)
        await changed()
        return {"ok": True}

    @app.get("/api/peril/state")
    async def peril_state():
        """What every screen gets over the WebSocket, for tools and tests."""
        return {"peril": peril.view(conn, the_party()["id"])}

    @app.get("/api/peril/card")
    async def peril_card():
        """The response before it's revealed: only the judge's card asks for this."""
        return {"card": peril.card(conn, the_party()["id"])}

    @app.post("/api/survey")
    async def survey_action(body: SurveyBody):
        """Every Household Quarrel control, from the TV or the judge's card, goes through here."""
        party_id = the_party()["id"]
        b = body
        actions = {
            "new": lambda: survey.new_game(conn, party_id, b.rounds, b.fresh_names),
            "rounds": lambda: survey.set_rounds(conn, party_id, b.rounds),
            "rename_team": lambda: survey.rename_team(conn, party_id, b.team, b.name),
            "start": lambda: survey.start(conn, question_bank, party_id),
            "show_question": lambda: survey.show_question(conn, party_id),
            "buzz": lambda: survey.buzz(conn, party_id, b.team),
            "reveal": lambda: survey.reveal(conn, party_id, b.rank),
            "reveal_rest": lambda: survey.reveal_rest(conn, party_id),
            "strike": lambda: survey.strike(conn, party_id),
            "control": lambda: survey.take_control(conn, party_id, b.team),
            "swap": lambda: survey.swap_question(conn, question_bank, party_id),
            "next": lambda: survey.next_round(conn, question_bank, party_id),
            "finish": lambda: survey.finish_early(conn, question_bank, party_id),
            "undo": lambda: survey.undo(conn, party_id),
            "fix_score": lambda: survey.fix_score(conn, party_id, b.team, b.amount),
        }
        if b.action not in actions:
            return JSONResponse({"error": "bad_action", "message": f"Unknown action {b.action}."}, 400)
        try:
            actions[b.action]()
        except party.ActionError as err:
            return refused(err)
        await changed()
        return {"ok": True}

    @app.get("/api/survey/card")
    async def survey_card():
        """The judge's card: every answer on the board, revealed or not. Never sent to the TV."""
        return {"card": survey.card(conn, the_party()["id"])}

    # The night ------------------------------------------------------------------

    @app.post("/api/night")
    async def night_action(body: NightBody):
        """Every tap on the tablet or a phone, and the TV saying its show is over (SPEC §5)."""
        party_id = the_party()["id"]
        args = body.model_dump(exclude={"action", "at"})
        try:
            if body.action == "new":
                night.start_new(conn, party_id, games_list())
            elif body.action == "open":
                await open_game(party_id, body.at, body.match)
            else:
                if body.action == "call_back" and own_song.exists():
                    args["song"] = night.SONG_SECONDS
                night.act(conn, party_id, body.action, body.at, **args)
        except clues.CluesMissing as err:
            return JSONResponse({"error": "no_clues", "message": str(err)}, 503)
        except party.ActionError as err:
            return refused(err)
        except ValueError as err:   # the games list was edited, and has a mistake in it
            return JSONResponse({"error": "bad_games", "message": str(err)}, 409)
        await changed()
        return {"ok": True}

    async def open_game(party_id: int, at: int | None, match: int | None) -> None:
        """Put one of our games on the TV, with the night's sides as its teams."""
        _, now = night.current(conn, party_id) or (None, None)
        if not now or (at is not None and at != now["at"]):
            raise party.ActionError("The night has moved on.", "moved_on")
        game = night_games.wants(now, match)
        clue_db_ready = await clue_conn() if game == "peril" else None
        game_id = night_games.set_up(conn, clue_db_ready, party_id, game, now["sides"])
        night.act(conn, party_id, "opened", now["at"], game=game, game_id=game_id)

    @app.get("/api/night/secret")
    async def night_secret():
        """An answer, or a word to act out: only the tablet asks for it."""
        return {"secret": night.secret(conn, the_party()["id"])}

    @app.get("/api/night/song")
    def night_song():
        if not own_song.exists():
            return JSONResponse({"error": "no_song"}, 404)
        return FileResponse(own_song, media_type="audio/mpeg")

    # Live updates -----------------------------------------------------------------

    @app.websocket("/ws")
    async def live(ws: WebSocket):
        await ws.accept()
        p = the_party()
        screen = Screen(ws)
        hub.screens.add(screen)
        await hub.send(screen, {"type": "hello"})
        await hub.send(screen, {"type": "state", "state": state()})
        if pads and not app.state.away:
            await hub.send(screen, pads.snapshot())
        await hub.send(screen, hub.phones())
        try:
            while True:
                message = json.loads(await ws.receive_text())
                screen.heard = time.monotonic()
                if message.get("type") == "ping":
                    await hub.send(screen, {"type": "pong"})
                elif message.get("type") == "sync":
                    await hub.send(screen, {"type": "state", "state": state()})
                elif message.get("type") == "buzzer":
                    # A phone buzzer picked a team (or let go of one): the TV shows who's in.
                    game, team = message.get("game"), message.get("team")
                    screen.buzzer = (game, team) if game in ("peril", "survey") and isinstance(team, int) else None
                    await hub.broadcast_phones()
                elif message.get("type") == "judge":
                    screen.judge = True   # the TV shows the judge is here, and offers the code again if they drop
                    hub.changing_judge = False
                    await hub.broadcast_phones()
                elif message.get("type") == "music":
                    # The TV says how loud the playlist should be; only the console's own screen may.
                    if music and ws.client and ws.client.host in ("127.0.0.1", "::1"):
                        music.fade_to(int(message.get("level") or 0))
                elif message.get("type") == "change_judge":
                    await hub.change_judge()
                elif message.get("type") == "buzz":
                    # Over the open socket, not HTTP: the fastest path from a phone.
                    game = survey if message.get("game") == "survey" else peril
                    try:
                        if game.buzz(conn, p["id"], message.get("team")):
                            await changed()
                    except party.ActionError:
                        pass
        except (WebSocketDisconnect, json.JSONDecodeError, RuntimeError):
            pass
        finally:
            hub.screens.discard(screen)
            if screen.buzzer or screen.judge:
                await hub.broadcast_phones()

    # Phones keep old copies of the scripts and styles unless told to check: after
    # an update, a page would load the new HTML with last version's styles. With
    # no-cache the browser asks every time; an unchanged file is a quick "304".
    @app.middleware("http")
    async def check_for_updates(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
