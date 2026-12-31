"""Choosing games for a round. Nothing here knows about the database or the screens."""

from __future__ import annotations

import random
from collections.abc import Collection

from .games import ROOM, SIZES

FINALE_CHOICES = 3       # games to pick one from, before each match of the playoffs
MANY = 7                 # more matches than this at once is a lot to run: only when there's no other way


class NoGame(Exception):
    """Nothing on the shelf fits. The message is for the tablet."""


def pool(games: list[dict], size: str, *, gone: set[str], judges: bool = True) -> list[dict]:
    """The games that could be drawn for this size: "room", "1v1"..., or "finale" (kept for the playoffs)."""
    def fits(game):
        if game["name"] in gone or (game["judged"] and not judges):
            return False
        return game["finale"] if size == "finale" else (not game["finale"] and size in game["who"])
    return [g for g in games if fits(g)]


def in_order(games: list[dict], rng: random.Random, picked: Collection[str]) -> list[str]:
    """Their names, shuffled, with the ones people picked in front."""
    names = [g["name"] for g in rng.sample(games, len(games))]
    return sorted(names, key=lambda name: name not in picked)


def one(games: list[dict], size: str, rng: random.Random, *, gone: set[str], judges: bool = True, picked: Collection[str] = ()) -> str:
    choices = _for_playoffs(games, gone) if size == "finale" else [pool(games, size, gone=gone, judges=judges)]
    for some in choices:
        if some:
            return in_order(some, rng, picked)[0]
    raise NoGame(f"No other {'playoff' if size == 'finale' else 'whole-room' if size == ROOM else size} game left on the shelf.")


def _for_playoffs(games: list[dict], gone: set[str]) -> list[list[dict]]:
    """The games kept for the playoffs, then any other 1v1 with a clear winner, for when those run out."""
    return [pool(games, "finale", gone=gone), pool(games, "1v1", gone=gone, judges=False)]


def finale(games: list[dict], rng: random.Random, *, gone: set[str], picked: Collection[str] = ()) -> list[dict]:
    names = [name for some in _for_playoffs(games, gone) for name in in_order(some, rng, picked)][:FINALE_CHOICES]
    if not names:
        raise NoGame("No playoff games left on the shelf.")
    return [{"name": name, "size": "finale"} for name in names]


def mixes(per_side: int) -> list[list[str]]:
    """Every mix of 1v1, 2v2 and 3v3 that uses a whole team, in an odd number of matches, so there's no tie."""
    found = []
    for threes in range(per_side // 3 + 1):
        for twos in range((per_side - 3 * threes) // 2 + 1):
            ones = per_side - 3 * threes - 2 * twos
            if (ones + twos + threes) % 2:
                found.append(["3v3"] * threes + ["2v2"] * twos + ["1v1"] * ones)
    return found


def split(games: list[dict], per_side: int, rng: random.Random, *, gone: set[str], judges: bool = True,
          picked: Collection[str] = ()) -> list[dict]:
    """A split round: a different game for every match."""
    choices = {size: pool(games, size, gone=gone, judges=judges) for size in SIZES}
    possible = mixes(per_side)
    rng.shuffle(possible)
    possible.sort(key=lambda sizes: max(0, len(sizes) - MANY))
    for sizes in possible:
        if names := _different_games(sizes, choices, rng, picked):
            return [{"name": name, "size": size} for name, size in zip(names, sizes)]
    raise NoGame(f"Not enough games left for {per_side} on a side{'' if judges else ' without judges'}. Put some back, or add more.")


def _different_games(sizes: list[str], choices: dict[str, list[dict]], rng: random.Random, picked: Collection[str]) -> list[str] | None:
    """A game for every match, none of them twice. A match whose games are all taken asks the match
    that has one of them to find another (matching with augmenting paths), so if it can be done, it is."""
    taken: dict[str, int] = {}         # game -> which match has it
    options = [in_order(choices[size], rng, picked) for size in sizes]

    def find(match: int, asked: set[str]) -> bool:
        for name in options[match]:
            if name not in asked:
                asked.add(name)
                if name not in taken or find(taken[name], asked):
                    taken[name] = match
                    return True
        return False

    if not all(find(match, set()) for match in range(len(sizes))):
        return None
    by_match = {match: name for name, match in taken.items()}
    return [by_match[match] for match in range(len(sizes))]
