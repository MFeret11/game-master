"""The night as it's saved: one document, a dict (migrations/014_night.sql), and the questions
every step asks about it: who's here, who's on which team, the scores.
"""

from __future__ import annotations

import json
import random
import sqlite3
from collections import Counter

from ..db import transaction
from ..party import ActionError, log_event
from ..team_names import NAME_MAX
from .draw import KINDS

rng = random.Random()
TEAM_COLORS = ("Blue", "Red", "Green", "Purple")   # a new team is named after its color (night.css)
TEAMS_MIN, TEAMS_MAX = 2, 4
TEAM_NAME_MAX = NAME_MAX         # the same as in our own games, which use these names
PLAYER_NAME_MAX = 14             # what fits on the TV
ROUNDS, ROUNDS_MIN, ROUNDS_MAX = 10, 2, 20
PLAYERS_MIN = 2                 # one match. From four on, half of them play while the others judge
HIDDEN_ROUNDS = 1               # the scores are hidden from this many rounds before the last
# The order of the rounds, over and over until the night is done: is it a group game?
CADENCES = {"turns": (True, False), "challenges": (True, False, False), "groups": (True, True, False), "only": (False,)}
# The phases where the TV puts on a show, and says when it's done (the action "drawn").
DRAWING = ("captains", "dealing", "group", "games", "names", "awards", "finalists")


def fresh(games: list[dict]) -> dict:
    games = json.loads(json.dumps(games))   # our own copy: "used" changes during the night
    return {
        "phase": "lobby", "at": 1, "round": 0, "rounds": ROUNDS, "wave": 0,
        # The plan: how teams are picked, the order of the rounds (and the ones changed by hand), the kinds of match.
        "teams_by": "captains", "cadence": "turns", "flipped": [], "kinds": list(KINDS),
        "teams": list(TEAM_COLORS[:TEAMS_MIN]), "captains": [], "order": [],
        "dealt": [],                  # teams at random: the players, in the order the TV brings them up
        "shown": 0,                   # captains tapped by hand, who are up on the TV already
        # out: sitting this round out. skip: will sit the next one out. home: gone to bed.
        "players": [],
        "challenges": [g for g in games if not g["group"]], "group_games": [g for g in games if g["group"]],
        "results": [],                # {"round", "name", "winners", "players"}, and "team" or "judges": every point there is
        "ballots": [],                # every vote of the night, to settle an argument: {"round", "name", "sides", "votes", "winner"}
        "crews": [], "matches": [],   # the whole round: a match's "wave" is the half it's in, 0 or 1
        "missing": [],                # players a stand-in replaced this half: not to be drawn for anything else in it
        "met": [], "stood_in": {},
        "roller": None, "pick": None, "sides": [], "vetoed": False,
        "spin": None,                 # one card being drawn again: {"n", "match", "player"}
        "spot": None,                 # the match that has the whole TV: {"match", "n", "show", "secret", "seconds", ...}
        "opened": None,               # one of our games is on the TV: {"game", "id"}
        "said": None,                 # the last thing for the TV to announce: {"n", "text"}
        "awards": [], "finalists": [], "champion": None, "until": None,
    }


def from_saved(state: str) -> dict:
    """A saved night. One saved before an update gets what it lacks from a fresh one."""
    night = {**fresh([]), **json.loads(state)}
    for match in night["matches"]:
        match.setdefault("wave", night["wave"])
    for i, player in enumerate(night["players"]):
        player.setdefault("id", f"player-{i}")
    return night


def current(conn: sqlite3.Connection, party_id: int) -> tuple[int, dict] | None:
    row = conn.execute("SELECT id, state FROM night WHERE party_id = ? ORDER BY id DESC LIMIT 1", (party_id,)).fetchone()
    return (row["id"], from_saved(row["state"])) if row else None


def start_new(conn: sqlite3.Connection, party_id: int, games: list[dict]) -> None:
    with transaction(conn):
        conn.execute("INSERT INTO night (party_id, state) VALUES (?, ?)", (party_id, json.dumps(fresh(games))))
        log_event(conn, party_id, "night_new", "A new night")


# Asking about it ----------------------------------------------------------------------


def player_at(night: dict, player: int) -> dict:
    if not isinstance(player, int) or not 0 <= player < len(night["players"]):
        raise ActionError("Who's that?", "no_player")
    return night["players"][player]


def match_at(night: dict, match: int) -> dict:
    if not isinstance(match, int) or not 0 <= match < len(night["matches"]):
        raise ActionError("That match is gone.", "no_match")
    return night["matches"][match]


def name_of(night: dict, player: int) -> str:
    return night["players"][player]["name"]


def names_of(night: dict, players: list[int]) -> str:
    return " & ".join(name_of(night, p) for p in players)


def here(night: dict) -> list[int]:
    """Everyone who can be drawn this round."""
    return [i for i, p in enumerate(night["players"]) if not p["out"] and not p["home"]]


def on_team(night: dict, team: int) -> list[int]:
    return [i for i, p in enumerate(night["players"]) if p["team"] == team]


def is_group(night: dict, number: int) -> bool:
    """Is this round a group game? If not, it's challenges."""
    pattern = CADENCES[night["cadence"]]
    return pattern[(number - 1) % len(pattern)] != (number in night["flipped"])


def plan(night: dict) -> list[bool]:
    """Every round tonight: is it a group game?"""
    return [is_group(night, number) for number in range(1, night["rounds"] + 1)]


def on_now(night: dict) -> list[dict]:
    """The matches of the half that's playing."""
    return [m for m in night["matches"] if m["wave"] == night["wave"]]


def scores(night: dict) -> dict[int, int]:
    won = Counter(p for result in night["results"] for p in result["winners"])
    return {i: won[i] for i in range(len(night["players"]))}


def times_judged(night: dict) -> dict[int, int]:
    """How often each player voted on a judged match. (Everyone keeps an eye on something every round.)"""
    return dict(Counter(p for result in night["results"] for p in result.get("judges", [])))


def scores_hidden(night: dict) -> bool:
    return night["round"] >= night["rounds"] - HIDDEN_ROUNDS and night["round"] > 0 and night["phase"] != "end"


# Things for the TV --------------------------------------------------------------------


def say(night: dict, text: str) -> None:
    night["said"] = {"n": ((night["said"] or {}).get("n") or 0) + 1, "text": text}


def spin_again(night: dict, match: int, player: int | None = None) -> None:
    night["spin"] = {"n": ((night["spin"] or {}).get("n") or 0) + 1, "match": match, "player": player}
