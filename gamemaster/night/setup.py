"""Before the first round: how many teams, the captains, the draft, the teams' names."""

from __future__ import annotations

from ..party import ActionError
from .document import PLAYERS_MIN, ROUNDS_MAX, ROUNDS_MIN, TEAM_COLORS, TEAM_NAME_MAX, TEAMS_MAX, TEAMS_MIN, name_of, player_at, rng

def count_teams(night, count=0):
    if not isinstance(count, int) or not TEAMS_MIN <= count <= TEAMS_MAX:
        raise ActionError(f"{TEAMS_MIN} to {TEAMS_MAX} teams.", "bad_count")
    night["teams"] = list(TEAM_COLORS[:count])
    night["captains"] = night["captains"][:count]


def tap_captain(night, player=None):
    player_at(night, player)
    if player in night["captains"]:
        night["captains"].remove(player)
    elif len(night["captains"]) < len(night["teams"]):
        night["captains"].append(player)
    else:
        raise ActionError("Every team has a captain. Tap one to take them off.", "full")


def _enough_players(night) -> None:
    need = max(PLAYERS_MIN, 2 * len(night["teams"]))
    if len(night["players"]) < need:
        raise ActionError(f"It takes at least {need} players.", "too_few")


def draw_captains(night):
    _enough_players(night)
    chosen = night["captains"]
    others = [i for i in range(len(night["players"])) if i not in chosen]
    if len(chosen) == len(night["teams"]):
        return start_draft(night)
    night["shown"] = len(chosen)
    night["captains"] = chosen + rng.sample(others, len(night["teams"]) - len(chosen))
    night["phase"] = "captains"


def start_draft(night):
    for team, player in enumerate(night["captains"]):
        night["players"][player]["team"] = team
    night["order"] = rng.sample(range(len(night["teams"])), len(night["teams"]))   # the coin flip
    night["phase"] = "draft"


def undrafted(night: dict) -> list[int]:
    return [i for i, p in enumerate(night["players"]) if p["team"] is None]


def picking(night: dict) -> int:
    """Whose pick it is: down the order, then back up (A B B A A B)."""
    teams = len(night["teams"])
    turn, place = divmod(len(night["players"]) - len(undrafted(night)) - teams, teams)
    return night["order"][teams - 1 - place if turn % 2 else place]


def draft_player(night, player=None):
    if player_at(night, player)["team"] is not None:
        raise ActionError(f"{name_of(night, player)} is taken.", "taken")
    night["players"][player]["team"] = picking(night)
    if not undrafted(night):
        night["phase"] = "teams"


def draft_rest(night):
    while left := undrafted(night):
        night["players"][rng.choice(left)]["team"] = picking(night)
    night["phase"] = "teams"


def name_team(night, team=None, name=""):
    if not isinstance(team, int) or not 0 <= team < len(night["teams"]):
        raise ActionError("That team is gone.", "no_team")
    name = " ".join((name or "").split())[:TEAM_NAME_MAX] or TEAM_COLORS[team]
    if name.casefold() in [t.casefold() for i, t in enumerate(night["teams"]) if i != team]:
        raise ActionError("Another team has that name.", "name_taken")
    night["teams"][team] = name


def set_rounds(night, count=0):
    night["rounds"] = max(ROUNDS_MIN, night["round"], min(ROUNDS_MAX, count))
