"""Team names carried from one game to the other, so they're typed once a night.

Peril and Household Quarrel keep their own teams. When both have two, whichever
game's names were set last (typed in, or a game started) are used in the other
one too. With three or more Peril teams there's nothing to carry: people have to
regroup for Household Quarrel anyway.
"""

from __future__ import annotations

import sqlite3

from .db import transaction
from .party import log_event

# A new team is named after its color (team-1 ... team-6 in static/shared/base.css), so
# nobody has to type at the start. Anyone can rename a team from a phone.
TEAM_COLORS = ("Blue", "Red", "Green", "Purple", "Orange", "Pink")

NAME_MAX = 64     # letters, in every game: with six teams, what a score sign on the TV can still hold

OTHER = {"peril": "survey", "survey": "peril"}
LABEL = {"peril": "Peril", "survey": "Household Quarrel"}
# The log entries that mean "these are the teams now", after the game's name: peril_new...
NAMES_SET = ("new", "names", "team_add", "team_remove", "start")


def _latest(conn, party_id: int, game: str) -> tuple[sqlite3.Row | None, list[sqlite3.Row]]:
    """A game's latest round of play and its teams. game is "peril" or "survey", never from a request."""
    row = conn.execute(f"SELECT * FROM {game}_game WHERE party_id = ? ORDER BY id DESC LIMIT 1", (party_id,)).fetchone()
    if not row:
        return None, []
    return row, conn.execute(f"SELECT team, name FROM {game}_team WHERE game_id = ? ORDER BY team", (row["id"],)).fetchall()


def _names_set_at(conn, party_id: int, game: str) -> int:
    """When a game's names were last set, as a place in the log."""
    kinds = [f"{game}_{kind}" for kind in NAMES_SET]
    marks = ", ".join("?" * len(kinds))
    return conn.execute(f"SELECT COALESCE(MAX(id), 0) FROM event WHERE party_id = ? AND kind IN ({marks})",
                        (party_id, *kinds)).fetchone()[0]


def from_other_game(conn, party_id: int, game: str) -> list[str] | None:
    """The other game's two names, if they're newer than this game's. None: keep this game's own."""
    mine, my_teams = _latest(conn, party_id, game)
    theirs, their_teams = _latest(conn, party_id, OTHER[game])
    if not theirs or len(their_teams) != 2 or (mine and len(my_teams) != 2):
        return None
    if mine and _names_set_at(conn, party_id, game) > _names_set_at(conn, party_id, OTHER[game]):
        return None
    # A team still called by its color takes the color it has in this game.
    numbers = [t["team"] for t in my_teams] or [1, 2]
    return [TEAM_COLORS[number - 1] if t["name"] in TEAM_COLORS else t["name"]
            for number, t in zip(numbers, their_teams)]


def carry_over(conn, party_id: int, game: str) -> None:
    """The TV opened this game: if it's waiting to start, it gets the other game's newer names."""
    mine, my_teams = _latest(conn, party_id, game)
    if not mine or mine["status"] != "setup":
        return                                    # a new game asks for the names itself
    names = from_other_game(conn, party_id, game)
    if not names or names == [t["name"] for t in my_teams]:
        return
    with transaction(conn):
        for team, name in zip(my_teams, names):
            conn.execute(f"UPDATE {game}_team SET name = ? WHERE game_id = ? AND team = ?", (name, mine["id"], team["team"]))
        log_event(conn, party_id, f"{game}_names", f"{LABEL[game]}: " + " vs ".join(names))
