"""The players: joining, leaving, sitting out, changing teams. Any time of the night."""

from __future__ import annotations

import uuid

from ..party import ActionError, clean_name
from .document import PLAYER_NAME_MAX, on_team, player_at

NO_TEAMS_YET = ("lobby", "plan", "captains", "draft")


def checked_name(name: str) -> str:
    name = clean_name(name)
    if len(name) > PLAYER_NAME_MAX:
        raise ActionError(f"Keep it to {PLAYER_NAME_MAX} letters.", "bad_name")
    return name


def add_player(night, name=""):
    name = checked_name(name)
    if any(p["name"].casefold() == name.casefold() for p in night["players"]):
        raise ActionError(f"{name} is already here. Add a last initial?", "name_taken")
    team = None if night["phase"] in NO_TEAMS_YET else smallest_team(night)
    # Mid-round, they're in from the next one: this round is already dealt.
    dealt = night["phase"] not in (*NO_TEAMS_YET, "dealing", "teams", "rest")
    # The id is how a phone knows which player it belongs to: places in the list move up when someone is removed.
    night["players"].append({"id": uuid.uuid4().hex[:12], "name": name, "team": team, "skip": False, "out": dealt, "home": False})


def smallest_team(night: dict) -> int:
    counts = [len(on_team(night, t)) for t in range(len(night["teams"]))]
    return counts.index(min(counts))


def rename_player(night, player=None, name=""):
    name = checked_name(name)
    if any(p["name"].casefold() == name.casefold() for i, p in enumerate(night["players"]) if i != player):
        raise ActionError(f"There's already a {name}.", "name_taken")
    player_at(night, player)["name"] = name


def remove_player(night, player=None):
    """Only before the teams: later on, someone who leaves goes home and keeps their points."""
    player_at(night, player)
    del night["players"][player]
    night["captains"] = [c - (c > player) for c in night["captains"] if c != player]


def move_player(night, player=None, team=None):
    if not isinstance(team, int) or not 0 <= team < len(night["teams"]):
        raise ActionError("That team is gone.", "no_team")
    player_at(night, player)["team"] = team


def skip_round(night, player=None):
    p = player_at(night, player)
    p["skip"] = not p["skip"]


def go_home(night, player=None):
    p = player_at(night, player)
    p["home"] = not p["home"]
    if not p["home"]:
        p["out"] = night["phase"] not in ("lobby", "plan", "teams", "rest")   # back from the next round


def with_id(night: dict, player_id: str) -> int:
    """The player a phone belongs to."""
    for i, p in enumerate(night["players"]):
        if p["id"] == player_id:
            return i
    raise ActionError("You're not on the list any more. Type your name again.", "no_player")
