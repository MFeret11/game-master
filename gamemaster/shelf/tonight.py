"""The evening as it's saved, and everything a tap can do to it.

One document (a dict, saved as JSON; migrations/015_shelf.sql). An action changes it and saves it,
with the copy before kept for Undo. The TV and the tablet draw whatever view() returns.
"""

from __future__ import annotations

import inspect
import json
import random
import sqlite3

from .. import clock
from ..db import transaction
from ..party import ActionError, log_event
from . import draw, teams
from .games import ROOM, SIZES

rng = random.Random()
UNDO_MAX = 50
PER_SIDE_MAX = 20
PLAYERS_MAX = 40
SCORE_MAX = 99
SEASON_WINS = 4           # best of seven: the first team to win this many rounds takes the season
SCENES = ("shelf", "teams", "supplies")
# How long the TV's shows take. The tablet doesn't give anything away before they're over.
DRAW_SECONDS = 3.2
PAIR_SECONDS = 2.4
CALL_SECONDS = 2.6        # one match of a split round: who plays, then what


def fresh() -> dict:
    return {
        "at": 1,              # goes up with every step. A tap says which one it was made on (act())
        "scene": "shelf",     # what the TV shows when no games are out
        "players": [],        # {"id", "name", "rival": an id or None, "team": "red", "blue" or None}
        "reveal": None,       # the split, for the TV to show: {"start": time, "order": [[red, blue], [someone alone]]}
        "off": [],            # games left off tonight's shelf
        "picked": [],         # games someone asked for: drawn before the others
        "played": [],
        "twice": [],          # who has played twice in a split round, because their team is smaller: an id for each time
        "met": [],            # who has played whom in a split round: [red, blue] ids
        # Only what someone felt like tapping in. Nothing asks for it, and nothing waits for it.
        "score": {"red": 0, "blue": 0},       # rounds won
        "wins": [],           # matches won: {"winners": [ids], "losers": [ids]}
        # The games that are out: {"start", "kind", "judges", "games": [{"name", "size", "red", "blue", "won"}], "passed": swapped away}.
        # red and blue: who plays it, in a split round once there are teams. won: "red", "blue", or None if nobody said.
        "draw": None,
        "held": None,         # the game whose box is in front
        "lid": False,         # is it open?
        "clock": None,        # its timer: when it runs out
        "playing": None,      # one of our own games has the TV
    }


# Reading and saving -------------------------------------------------------------------


def load(conn: sqlite3.Connection, party_id: int) -> dict:
    row = conn.execute("SELECT state FROM shelf WHERE party_id = ?", (party_id,)).fetchone()
    return {**fresh(), **json.loads(row["state"])} if row else fresh()


def _save(conn: sqlite3.Connection, party_id: int, tonight: dict, what: str) -> None:
    """Call inside a transaction."""
    conn.execute("INSERT INTO shelf (party_id, state) VALUES (?, ?) ON CONFLICT (party_id) DO UPDATE SET state = excluded.state",
                 (party_id, json.dumps(tonight)))
    log_event(conn, party_id, "shelf", what)


def view(conn: sqlite3.Connection, party_id: int, games: list[dict], problem: str = "") -> dict:
    """What the screens are sent."""
    tonight = load(conn, party_id)
    known = {g["name"] for g in games}
    if tonight["draw"]:         # after an Undo it can name a game that has left the list since
        tonight["draw"]["games"] = [{**NOBODY, **g} for g in tonight["draw"]["games"] if g["name"] in known]
        if not tonight["draw"]["games"]:
            tonight.update(PUT_AWAY)
    if tonight["held"] not in known:
        tonight["held"] = None
    last = conn.execute("SELECT label FROM shelf_undo WHERE party_id = ? ORDER BY id DESC LIMIT 1", (party_id,)).fetchone()
    left = [g for g in games if g["name"] not in {*tonight["off"], *tonight["played"]}]
    counts = {size: len(draw.pool(left, size, gone=set())) for size in (ROOM, *SIZES, "finale")}
    return {**tonight, "points": points(tonight), "season_won": season_won(tonight), "games": games, "left": counts, "problem": problem, "undo": last["label"] if last else None,
            "now": clock.now(), "draw_seconds": DRAW_SECONDS, "pair_seconds": PAIR_SECONDS, "call_seconds": CALL_SECONDS}


def points(tonight: dict) -> dict[str, int]:
    """Everyone's total, from what was written down: one for each round their team won, one for each match of their own."""
    return {p["id"]: tonight["score"].get(p["team"], 0) + sum(p["id"] in win["winners"] for win in tonight["wins"])
            for p in tonight["players"]}


def season_won(tonight: dict) -> str | None:
    """The team that has won enough rounds, if it's being written down. Nothing stops there: it's only said on the screens."""
    red, blue = tonight["score"]["red"], tonight["score"]["blue"]
    return None if max(red, blue) < SEASON_WINS or red == blue else "red" if red > blue else "blue"


# The players and the teams ------------------------------------------------------------


def add_player(tonight, name=""):
    if len(tonight["players"]) >= PLAYERS_MAX:
        raise ActionError(f"{PLAYERS_MAX} people is as many as fit on the TV.", "full")
    teams.add(tonight, name, rng)


def remove_player(tonight, player=""):
    teams.remove(tonight, player)
    if tonight["reveal"]:
        order = [[p for p in pair if p != player] for pair in tonight["reveal"]["order"]]
        tonight["reveal"]["order"] = [pair for pair in order if pair]
    for game in (tonight["draw"] or {}).get("games", []):
        for color in teams.OTHER:
            game[color] = [p for p in game.get(color, []) if p != player]


def rivals(tonight, player="", other=""):
    teams.make_rivals(tonight, player, other)


def not_rivals(tonight, player=""):
    teams.part(tonight, teams.find(tonight, player))


def switch_team(tonight, player=""):
    person = teams.find(tonight, player)
    if not person["team"]:
        raise ActionError("There are no teams yet.", "no_teams")
    person["team"] = teams.OTHER[person["team"]]


def split_teams(tonight):
    tonight["reveal"] = {"order": teams.split(tonight, rng), "start": clock.now()}
    tonight["scene"] = "teams"
    for game in (tonight["draw"] or {}).get("games", []):      # drawn for the old teams
        game.update(NOBODY)


def new_evening(tonight):
    """Nobody here, nothing played. What was left off the shelf stays off."""
    tonight.update({**fresh(), "off": tonight["off"], "at": tonight["at"]})


def show(tonight, scene=""):
    if scene not in SCENES:
        raise ActionError("The TV can't show that.", "no_scene")
    tonight["scene"] = scene


# The shelf ----------------------------------------------------------------------------


def leave_off(tonight, game="", on=True):
    """on: leave it off tonight's shelf. Otherwise put it back."""
    tonight["off"] = [g for g in tonight["off"] if g != game] + ([game] if on else [])
    if on:
        tonight["picked"] = [g for g in tonight["picked"] if g != game]


def pick(tonight, game="", on=True):
    """Someone wants to play this one: it's drawn before the ones nobody picked. on=False: never mind."""
    tonight["picked"] = [g for g in tonight["picked"] if g != game] + ([game] if on else [])
    if on:
        tonight["off"] = [g for g in tonight["off"] if g != game]


def play_again(tonight, game=""):
    """A played game goes back on the shelf."""
    tonight["played"] = [g for g in tonight["played"] if g != game]


# The draw -----------------------------------------------------------------------------


NOBODY = {"red": [], "blue": [], "won": None}
PUT_AWAY = {"draw": None, "held": None, "lid": False, "clock": None, "playing": None}
CLOSED = {"held": None, "lid": False, "clock": None, "playing": None}


def _gone(tonight: dict) -> set[str]:
    return {*tonight["off"], *tonight["played"]}


def _bring_out(tonight: dict, kind: str, games: list[dict], judges: bool = True, show_seconds: float = DRAW_SECONDS) -> None:
    """Games for the TV. A single one comes with its box in front."""
    tonight.update(PUT_AWAY, scene="shelf", held=games[0]["name"] if kind in ("room", "one") else None)
    tonight["draw"] = {"kind": kind, "games": games, "judges": judges, "passed": [], "start": clock.now(), "seconds": show_seconds}


def draw_room(tonight, games):
    _bring_out(tonight, "room", [{"name": draw.one(games, ROOM, rng, gone=_gone(tonight), picked=tonight["picked"]), "size": ROOM}])


def draw_split(tonight, games, per_side=0, judges=True):
    """With teams, everyone in them plays, and the draw says who plays whom. Without, or for another number, the room decides."""
    team_size = max(len(teams.team(tonight, color)) for color in teams.OTHER)
    per_side = per_side or team_size
    if not 1 <= per_side <= PER_SIDE_MAX:
        raise ActionError("How many on a side?", "no_size")
    out = draw.split(games, per_side, rng, gone=_gone(tonight), judges=judges, picked=tonight["picked"])
    calls = 0
    if per_side == team_size:
        for game, who in zip(out, teams.matchups(tonight, [int(game["size"][0]) for game in out], rng)):
            game.update(who)
            calls += bool(who["red"])
    _bring_out(tonight, "split", out, judges, DRAW_SECONDS + calls * CALL_SECONDS)


def draw_finale(tonight, games):
    _bring_out(tonight, "finale", draw.finale(games, rng, gone=_gone(tonight), picked=tonight["picked"]))


def pick_up(tonight, games, game=""):
    """A box in front: one of the games that are out, or any game straight off the shelf."""
    if tonight["draw"] and any(g["name"] == game for g in tonight["draw"]["games"]):
        tonight.update(CLOSED, held=game)
    elif tonight["draw"]:
        raise ActionError("Put the other games back first.", "games_out")
    elif any(g["name"] == game for g in games):
        _bring_out(tonight, "one", [{"name": game, "size": ""}], show_seconds=0)
    else:
        raise ActionError("That game isn't on the list any more.", "no_game")


def swap(tonight, games, game=""):
    """The room doesn't want this one: another that fits in its place."""
    out = tonight["draw"]
    at = next((i for i, g in enumerate(out["games"]) if g["name"] == game), None)
    if at is None or out["kind"] == "one":
        raise ActionError("That game isn't out.", "no_game")
    size, gone = out["games"][at]["size"], _gone(tonight) | {g["name"] for g in out["games"]}
    try:
        new = draw.one(games, size, rng, gone=gone | set(out["passed"]), judges=out["judges"], picked=tonight["picked"])
    except draw.NoGame:                                 # everything has been turned down once: start over
        new = draw.one(games, size, rng, gone=gone, judges=out["judges"], picked=tonight["picked"])
        out["passed"] = []
    out["passed"].append(game)
    out["games"][at] = {**out["games"][at], "name": new, "won": None}       # the same people play it
    if tonight["held"] == game:
        tonight.update(CLOSED, held=new)


def turn_lid(tonight, on=True):
    tonight["lid"] = on
    if not on:
        tonight["clock"] = None


def start_clock(tonight, games):
    seconds = next(g["seconds"] for g in games if g["name"] == tonight["held"])
    if not seconds:
        raise ActionError("This game has no timer.", "no_timer")
    tonight.update(lid=True, clock=clock.now() + seconds)


def stop_clock(tonight):
    tonight["clock"] = None


def play(tonight, games):
    """One of our own games gets the TV."""
    opens = next(g["opens"] for g in games if g["name"] == tonight["held"])
    if not opens:
        raise ActionError("This game isn't played on the TV.", "not_ours")
    tonight["playing"] = opens


def stop_playing(tonight):
    tonight["playing"] = None


def put_back(tonight):
    """The box in front goes back: to the others that are out, or to the shelf."""
    if tonight["held"] and tonight["draw"]["kind"] in ("split", "finale"):
        tonight.update(CLOSED)
    else:
        tonight.update(PUT_AWAY)


def played(tonight, won=None):
    """They've been played: off the shelf. A split round's all together; of the playoffs', only the one that was picked.
    won: the team that won the round, if someone wants it written down."""
    if won and (won not in teams.OTHER or tonight["draw"]["kind"] == "finale"):
        raise ActionError("Only Red or Blue can win a round.", "no_team")
    names = [g["name"] for g in tonight["draw"]["games"]]
    if tonight["draw"]["kind"] == "finale":
        if not tonight["held"]:
            raise ActionError("Which one did you play? Open it first.", "none_picked")
        names = [tonight["held"]]
    tonight["twice"] += teams.played_twice([{**NOBODY, **g} for g in tonight["draw"]["games"]])
    tonight["met"] += [list(pair) for g in tonight["draw"]["games"] for pair in teams.faced({**NOBODY, **g})]
    tonight["wins"] += [{"winners": g[g["won"]], "losers": g[teams.OTHER[g["won"]]]} for g in tonight["draw"]["games"] if g.get("won")]
    if won:
        tonight["score"][won] += 1
    tonight["played"] += [name for name in names if name not in tonight["played"]]
    tonight.update(PUT_AWAY)


def match_won(tonight, game="", team=""):
    """Who won a match of a split round. The same side again: never mind."""
    match = next((g for g in tonight["draw"]["games"] if g["name"] == game), None)
    if not match or team not in teams.OTHER or not match.get(team):
        raise ActionError("Nobody plays that one.", "no_match")
    match["won"] = None if match.get("won") == team else team


def set_score(tonight, red=0, blue=0):
    """Put the score right by hand."""
    tonight["score"] = {"red": min(max(red, 0), SCORE_MAX), "blue": min(max(blue, 0), SCORE_MAX)}


def skip_show(tonight):
    """The TV stops the show it's putting on, and goes to how it ends."""
    if tonight["draw"]:
        tonight["draw"]["seconds"] = 0
    if tonight["reveal"]:
        tonight["reveal"]["start"] = 0


# Doing one ----------------------------------------------------------------------------

# When an action makes sense.
ANY, GAMES_OUT, BOX_IN_FRONT = None, "draw", "held"

# action -> (when; what it does; its name on the Undo button). None: it only turns something on the TV, and Undo
# skips it. Anything that lasts needs a name, or Undo would quietly take it back along with the step before.
ACTIONS = {
    "add_player": (ANY, add_player, "a new player"),
    "remove_player": (ANY, remove_player, "a player removed"),
    "rivals": (ANY, rivals, "the rivals"),
    "not_rivals": (ANY, not_rivals, "the rivals"),
    "switch_team": (ANY, switch_team, "a move to the other team"),
    "split_teams": (ANY, split_teams, "the teams"),
    "new_evening": (ANY, new_evening, "the new evening"),
    "leave_off": (ANY, leave_off, "a change to the shelf"),
    "pick": (ANY, pick, "a change to the shelf"),
    "play_again": (ANY, play_again, "a change to the shelf"),
    "draw_room": (ANY, draw_room, "the draw"),
    "draw_split": (ANY, draw_split, "the draw"),
    "draw_finale": (ANY, draw_finale, "the draw"),
    "swap": (GAMES_OUT, swap, "the swap"),
    "played": (GAMES_OUT, played, "the game that was played"),
    "match_won": (GAMES_OUT, match_won, "who won"),
    "set_score": (ANY, set_score, "the score"),
    "skip_show": (ANY, skip_show, None),
    "put_back": (GAMES_OUT, put_back, "putting it back"),
    "pick_up": (ANY, pick_up, "picking a game"),
    "show": (ANY, show, None),
    "turn_lid": (BOX_IN_FRONT, turn_lid, None),
    "start_clock": (BOX_IN_FRONT, start_clock, None),
    "stop_clock": (BOX_IN_FRONT, stop_clock, None),
    "play": (BOX_IN_FRONT, play, None),
    "stop_playing": (ANY, stop_playing, None),
}


def act(conn: sqlite3.Connection, party_id: int, games: list[dict], action: str, at: int | None = None, **args) -> None:
    """One tap. Changes the evening and saves it, or raises ActionError and changes nothing.

    at: the step it was tapped on. If the evening has moved on since, it's refused, so a double tap or
    two screens at once can't do a thing twice. Args it doesn't take, or that are None, are left out."""
    tonight = load(conn, party_id)
    if at is not None and at != tonight["at"]:
        raise ActionError("That was already done.", "moved_on")
    if action == "undo":
        return _undo(conn, party_id, tonight)
    if action not in ACTIONS:
        raise ActionError(f"Unknown action {action}.", "bad_action")
    when, change, label = ACTIONS[action]
    if when and not tonight[when]:
        raise ActionError("No game is out.", "moved_on")
    before = json.dumps(tonight)
    takes = inspect.signature(change).parameters
    try:
        change(tonight, **{k: v for k, v in {**args, "games": games}.items() if k in takes and v is not None})
    except draw.NoGame as err:
        raise ActionError(str(err), "no_game") from None
    tonight["at"] += 1
    with transaction(conn):
        if label:
            conn.execute("INSERT INTO shelf_undo (party_id, label, state) VALUES (?, ?, ?)", (party_id, label, before))
            conn.execute("DELETE FROM shelf_undo WHERE party_id = ? AND id NOT IN"
                         " (SELECT id FROM shelf_undo WHERE party_id = ? ORDER BY id DESC LIMIT ?)", (party_id, party_id, UNDO_MAX))
        _save(conn, party_id, tonight, label or action)


def _undo(conn, party_id: int, tonight: dict) -> None:
    row = conn.execute("SELECT id, label, state FROM shelf_undo WHERE party_id = ? ORDER BY id DESC LIMIT 1", (party_id,)).fetchone()
    if not row:
        raise ActionError("Nothing to undo.", "nothing")
    # A timer or a game that was on the TV back then isn't any more.
    back = {**fresh(), **json.loads(row["state"]), "at": tonight["at"] + 1, "clock": None, "playing": None}
    with transaction(conn):
        conn.execute("DELETE FROM shelf_undo WHERE id = ?", (row["id"],))
        _save(conn, party_id, back, f"Took back: {row['label']}")


def open_page(conn: sqlite3.Connection, party_id: int) -> None:
    """The TV opened the shelf: whatever game it was playing is over."""
    if load(conn, party_id)["playing"]:
        act(conn, party_id, [], "stop_playing")


# When the games list changes ------------------------------------------------------------


def rename_game(conn: sqlite3.Connection, party_id: int, old: str | None, new: str) -> None:
    """The list changed: the evening goes by the new name. Also tells every screen, by being a new version."""
    tonight = load(conn, party_id)
    if old and old != new:
        for key in ("off", "picked", "played"):
            tonight[key] = [new if g == old else g for g in tonight[key]]
        for game in (tonight["draw"] or {}).get("games", []):
            game["name"] = new if game["name"] == old else game["name"]
        tonight["held"] = new if tonight["held"] == old else tonight["held"]
    with transaction(conn):
        _save(conn, party_id, tonight, f"Saved {new}")


def forget_game(conn: sqlite3.Connection, party_id: int, name: str) -> None:
    tonight = load(conn, party_id)
    for key in ("off", "picked", "played"):
        tonight[key] = [g for g in tonight[key] if g != name]
    if tonight["draw"] and any(g["name"] == name for g in tonight["draw"]["games"]):
        tonight.update(PUT_AWAY)
    with transaction(conn):
        _save(conn, party_id, tonight, f"Removed {name}")
