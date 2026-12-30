"""Before the first round: the plan for the night, the captains and the draft (or teams at random), the teams' names."""

from __future__ import annotations

from ..party import ActionError
from .document import (CADENCES, PLAYERS_MIN, ROUNDS_MAX, ROUNDS_MIN, TEAM_COLORS, TEAM_NAME_MAX, TEAMS_MAX, TEAMS_MIN,
                       name_of, plan, player_at, rng)
from .draw import KINDS

# The plan -----------------------------------------------------------------------------


def everyone_is_here(night):
    if len(night["players"]) < PLAYERS_MIN:
        raise ActionError(f"It takes at least {PLAYERS_MIN} players.", "too_few")
    night["phase"] = "plan"


def _needs_challenges(night) -> None:
    """Everyone on a team gets the same points from group games: without challenges, the whole room is in the final."""
    if all(plan(night)):
        raise ActionError("Keep a round of challenges: they decide who's in the final.", "no_challenges")


def set_rounds(night, count=0):
    night["rounds"] = max(ROUNDS_MIN, night["round"], min(ROUNDS_MAX, count))
    if not night["round"]:
        _needs_challenges(night)


def set_cadence(night, name=""):
    if name not in CADENCES:
        raise ActionError("Pick one of these.", "bad_cadence")
    night["cadence"], night["flipped"] = name, []
    _needs_challenges(night)


def flip_round(night, count=0):
    """One round changes: a group game becomes challenges, or the other way around."""
    if not 1 <= count <= night["rounds"]:
        raise ActionError("There's no such round.", "no_round")
    night["flipped"] = sorted({count} ^ set(night["flipped"]))
    _needs_challenges(night)


def flip_kind(night, name=""):
    """Leave a kind of match out of the challenges, or bring it back."""
    kinds = [k for k in KINDS if (k in night["kinds"]) != (k == name)]
    if not kinds:
        raise ActionError("Keep at least one kind of match.", "no_kind")
    if name in kinds and not any(name in g["play"] for g in night["challenges"]):
        raise ActionError(f"No {name} game in the hat. Add one under Games.", "no_game")
    night["kinds"] = kinds


def teams_by(night, name=""):
    if name not in ("captains", "random"):
        raise ActionError("Captains, or at random?", "bad_choice")
    night["teams_by"] = name


# The teams ----------------------------------------------------------------------------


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
    need = max(PLAYERS_MIN, len(night["teams"]))
    if len(night["players"]) < need:
        raise ActionError(f"{len(night['teams'])} teams need at least {need} players.", "too_few")


def draw_captains(night):
    _enough_players(night)
    chosen = night["captains"]
    others = [i for i in range(len(night["players"])) if i not in chosen]
    if len(chosen) == len(night["teams"]):
        return start_draft(night)
    night["shown"] = len(chosen)
    night["captains"] = chosen + rng.sample(others, len(night["teams"]) - len(chosen))
    night["phase"] = "captains"


def deal_teams(night):
    """Teams at random, no captains."""
    _enough_players(night)
    night["captains"], night["dealt"] = [], rng.sample(range(len(night["players"])), len(night["players"]))
    for turn, player in enumerate(night["dealt"]):
        night["players"][player]["team"] = turn % len(night["teams"])
    night["phase"] = "dealing"


def start_draft(night):
    for team, player in enumerate(night["captains"]):
        night["players"][player]["team"] = team
    night["order"] = rng.sample(range(len(night["teams"])), len(night["teams"]))   # the coin flip
    night["phase"] = "draft" if undrafted(night) else "teams"      # everyone may be a captain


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
