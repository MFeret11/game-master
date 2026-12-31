"""Who's here, who their rival is, and Red and Blue."""

from __future__ import annotations

import random
import uuid

from ..party import ActionError, clean_name

RED, BLUE = "red", "blue"
OTHER = {RED: BLUE, BLUE: RED}
NAME_MAX = 14            # letters: what fits on the TV
DEALS = 100              # tries at a round where nobody is in the same match twice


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


def matchups(tonight: dict, sizes: list[int], rng: random.Random) -> list[dict]:
    """Who plays whom in a split round, for matches of these sizes, which add up to the bigger team:
    [{"red": [ids], "blue": [ids]}, ...]. Rivals always face each other, in a 1v1 or across a bigger match.
    Someone on a smaller team plays twice, and it's whoever has done that the least so far."""
    left = {color: [p["id"] for p in team(tonight, color)] for color in (RED, BLUE)}
    if not left[RED] or not left[BLUE]:
        return [{RED: [], BLUE: []} for _ in sizes]
    few, many = sorted(left, key=lambda color: len(left[color]))
    again = sorted(left[few], key=lambda player: (tonight["twice"].count(player), rng.random()))
    couples = [(p["id"], p["rival"]) for p in team(tonight, RED) if p["rival"] in left[BLUE]]
    for red, blue in couples:
        left[RED].remove(red)
        left[BLUE].remove(blue)
    left[few] += [again[i % len(again)] for i in range(len(left[many]) - len(left[few]))]
    rng.shuffle(left[RED])
    couples += zip(left[RED], left[BLUE])
    for _ in range(DEALS):
        rng.shuffle(couples)
        deal = iter(couples)
        matches = [[next(deal) for _ in range(size)] for size in sizes]
        if all(len(set(side)) == len(side) for match in matches for side in zip(*match)):
            break
    # Very uneven teams can't avoid it: then that side is a person short.
    return [{RED: list(dict.fromkeys(red)), BLUE: list(dict.fromkeys(blue))} for red, blue in (zip(*match) for match in matches)]


def played_twice(games: list[dict]) -> list[str]:
    """Who was in more than one of these matches."""
    everyone = [player for game in games for player in game[RED] + game[BLUE]]
    return [player for player in dict.fromkeys(everyone) if everyone.count(player) > 1]
