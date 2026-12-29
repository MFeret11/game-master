"""Our own games, opened from the night: Household Quarrel, Peril and the Cabinet (SPEC §5.4).

The night's sides become the game's teams, in the same order, and the game's winner
comes back as a side, so nobody types a name or a score twice.
"""

from __future__ import annotations

import sqlite3

from .. import peril, survey
from ..party import ActionError
from ..team_names import NAME_MAX

WITH_TEAMS = ("survey", "peril")       # they have a judge, teams and a winner; the Cabinet has none of that
LABEL = {"survey": "Household Quarrel", "peril": "Peril", "roulette": "Cabinet of Challenge"}


def wants(night: dict, match: int | None) -> str:
    """Which of our games this group game, or this match, is played on."""
    if night["phase"] == "group_play":
        game = night["pick"]
    elif night["phase"] == "play" and isinstance(match, int) and 0 <= match < len(night["matches"]):
        game = night["matches"][match]["game"]
    else:
        raise ActionError("Nothing to open right now.", "moved_on")
    if not game["opens"]:
        raise ActionError(f"{game['name']} isn't played on the TV.", "not_ours")
    return game["opens"]


def set_up(conn: sqlite3.Connection, clue_db, party_id: int, game: str, sides: list[dict]) -> int | None:
    """A new game with the night's sides as its teams. Returns its id (the Cabinet has none)."""
    if game not in WITH_TEAMS:
        return None
    if game == "survey":
        game_id = survey.new_game(conn, party_id, fresh_names=True)
        module, numbers = survey, [t["team"] for t in survey.teams(conn, game_id)]
    else:
        game_id = peril.new_game(conn, clue_db, party_id, fresh_names=True)
        module = peril
        while len(numbers := [t["team"] for t in peril.teams(conn, game_id)]) != len(sides):
            if len(numbers) < len(sides):
                peril.add_team(conn, party_id)
            else:
                peril.remove_team(conn, party_id, numbers[-1])
    # Twice: a name can still be the other team's color the first time round.
    for number, side in 2 * list(zip(numbers, sides)):
        names = {t["team"]: t["name"] for t in module.teams(conn, game_id)}
        name = side["name"][:NAME_MAX].strip()
        if name.casefold() not in [n.casefold() for n in names.values()]:
            module.rename_team(conn, party_id, number, name)
    return game_id


def result(conn: sqlite3.Connection, party_id: int, opened: dict | None) -> dict | None:
    """The game on the TV, for the tablet: {"game", "label", "over", "winners"}; winners are side numbers."""
    if not opened:
        return None
    out = {"game": opened["game"], "label": LABEL[opened["game"]], "over": False, "winners": []}
    if opened["game"] in WITH_TEAMS:
        now = {"survey": survey, "peril": peril}[opened["game"]].view(conn, party_id)
        if now and now["status"] == "done":        # also after "Play again": the last one counts
            order = [t["team"] for t in now["teams"]]
            out.update(over=True, winners=[order.index(t) for t in now["winners"]])
    return out
