"""Who's here, who their rival is, and Red and Blue."""

from __future__ import annotations

import random
import uuid

from ..party import ActionError, clean_name

RED, BLUE = "red", "blue"
OTHER = {RED: BLUE, BLUE: RED}
NAME_MAX = 14            # letters: what fits on the TV


def find(tonight: dict, player_id: str) -> dict:
    for player in tonight["players"]:
        if player["id"] == player_id:
            return player
    raise ActionError("They're not on the list any more.", "no_player")


def team(tonight: dict, color: str) -> list[dict]:
    return [p for p in tonight["players"] if p["team"] == color]


def split_already(tonight: dict) -> bool:
    return any(p["team"] for p in tonight["players"])


def smaller(tonight: dict, rng: random.Random) -> str:
    """The team with fewer people, or either one if they're even."""
    red, blue = len(team(tonight, RED)), len(team(tonight, BLUE))
    return rng.choice((RED, BLUE)) if red == blue else RED if red < blue else BLUE


def add(tonight: dict, name: str, rng: random.Random) -> None:
    """Someone new. Once there are teams they join the smaller one, so two who arrive together get split up."""
    name = clean_name(name)
    if len(name) > NAME_MAX:
        raise ActionError(f"Keep it to {NAME_MAX} letters.", "bad_name")
    if any(p["name"].casefold() == name.casefold() for p in tonight["players"]):
        raise ActionError(f"{name} is already here. Add a last initial?", "name_taken")
    joins = smaller(tonight, rng) if split_already(tonight) else None
    tonight["players"].append({"id": uuid.uuid4().hex[:12], "name": name, "rival": None, "team": joins})


def remove(tonight: dict, player_id: str) -> None:
    player = find(tonight, player_id)
    part(tonight, player)
    tonight["players"].remove(player)


def part(tonight: dict, player: dict) -> None:
    """Not rivals any more."""
    if player["rival"]:
        find(tonight, player["rival"])["rival"] = None
        player["rival"] = None


def make_rivals(tonight: dict, player_id: str, other_id: str) -> None:
    one, other = find(tonight, player_id), find(tonight, other_id)
    if one is other:
        raise ActionError("A rival has to be someone else.", "same_player")
    part(tonight, one)
    part(tonight, other)
    one["rival"], other["rival"] = other["id"], one["id"]


def split(tonight: dict, rng: random.Random) -> list[list[str]]:
    """One of every pair to Red and the other to Blue, at random. Anyone without a rival fills up the
    smaller team. Returns the order to show them in: the pairs, then the rest one by one."""
    players = tonight["players"]
    if len(players) < 2:
        raise ActionError("It takes at least two people.", "too_few")
    for player in players:
        player["team"] = None
    pairs = [[p["id"], p["rival"]] for p in players if p["rival"] and p["id"] < p["rival"]]
    alone = [[p["id"]] for p in players if not p["rival"]]
    rng.shuffle(pairs)
    rng.shuffle(alone)
    for pair in pairs:
        rng.shuffle(pair)
        find(tonight, pair[0])["team"], find(tonight, pair[1])["team"] = RED, BLUE
    for [player] in alone:
        find(tonight, player)["team"] = smaller(tonight, rng)
    return pairs + alone
