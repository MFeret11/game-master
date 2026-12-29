"""The draw: who plays what (SPEC §5.4). No database and no screens, only the rules.

A wave is a list of matches. A match is a plain dict, because it is saved as JSON
with the rest of the night (document.py):

    game      the challenge, a dict from the games list (games_list.py)
    kind      one of SIDES, or FREE_FOR_ALL
    sides     lists of player ids: [[1, 4], [2, 7]] is 1 and 4 against 2 and 7
    judges    three player ids, or none
    votes     judge id -> side number (secret: view.py never shows them)
    winner    the winning side's number, or None
    rerolled  its game was swapped once already

Everything random goes through rng, so a test can repeat a draw.
"""

from __future__ import annotations

from collections import Counter
from random import Random

FREE_FOR_ALL = "free-for-all"
SIDES = {"1v1": (1, 1), "2v2": (2, 2), "3v3": (3, 3), "2v2v2": (2, 2, 2)}   # players on each side
KINDS = (*SIDES, FREE_FOR_ALL)
BY_SIZE = {2: ("1v1",), 3: (FREE_FOR_ALL,), 4: ("2v2",), 5: (FREE_FOR_ALL,), 6: ("3v3", "2v2v2")}
FOUR_ALONE = 0.5          # how often a match of four is a free-for-all, if the wave has none yet
SMALLEST, BIGGEST = 2, 6  # players in a match
JUDGES = 3
JUDGED_PER_WAVE = 2       # more would leave nobody free to just watch
DEALS_TRIED = 40          # how many ways to seat a wave are compared, to avoid rematches


class NoGame(Exception):
    """The games list has nothing for this many players."""


# Splitting a wave into matches ------------------------------------------------------


def splits(players: int, smallest: int = SMALLEST) -> list[list[int]]:
    """Every way to split this many players into matches, as match sizes."""
    if players == 0:
        return [[]]
    return [[size, *rest]
            for size in range(smallest, min(BIGGEST, players) + 1)
            for rest in splits(players - size, size)]


def _varied(sizes: list[int]) -> bool:
    """Mostly partners and small teams: one duel, one free-for-all and one match of six at most."""
    count = Counter(sizes)
    alone = len(sizes) == 1 and sum(sizes) > BIGGEST
    return count[2] <= 1 and count[3] + count[5] <= 1 and count[6] <= 1 and not alone


def shape(players: int, games: list[dict], rng: Random) -> list[tuple[int, str]]:
    """The wave's matches as (how many play, kind), using only kinds the games list has."""
    listed = {kind for game in games for kind in game["play"]}
    kinds = {size: [k for k in options if k in listed] for size, options in BY_SIZE.items()}
    if FREE_FOR_ALL in listed and not kinds[4]:
        kinds[4] = [FREE_FOR_ALL]
    possible = [s for s in splits(players) if all(kinds[size] for size in s)]
    if not possible:
        raise NoGame(f"No challenge in the hat works for {players} players.")
    sizes = list(rng.choice([s for s in possible if _varied(s)] or possible))
    rng.shuffle(sizes)
    out = [(size, rng.choice(kinds[size])) for size in sizes]
    if FREE_FOR_ALL in listed and not any(kind == FREE_FOR_ALL for _, kind in out) and rng.random() < FOUR_ALONE:
        for i, (size, _) in enumerate(out):
            if size == 4:
                out[i] = (4, FREE_FOR_ALL)
                break
    return out


# Drawing a game ---------------------------------------------------------------------


def draw_game(games: list[dict], kind: str, wave: list[dict], round_so_far: list[dict], late: bool,
              rng: Random, refused: tuple[str, ...] = ()) -> dict:
    """An unplayed game of this kind, marked as used in the list.

    wave: the games this wave already has; round_so_far: those plus the first wave's.
    refused: names that must not come up again (a veto, a re-roll). When nothing is left,
    the early and late marks stop counting; then the played games go back in the hat.
    """
    names = {g["name"] for g in round_so_far} | set(refused)
    judged = sum(g["judged"] for g in wave)
    screens = any(g["opens"] for g in round_so_far)   # one game that needs the TV a round
    wrong_time = "early" if late else "late"

    def fits(game: dict) -> bool:
        return (kind in game["play"] and game["name"] not in names
                and not (game["judged"] and judged >= JUDGED_PER_WAVE) and not (game["opens"] and screens))

    fitting = [g for g in games if fits(g)]
    if not fitting:   # a short list: better a repeat this round than no round
        fitting = [g for g in games if kind in g["play"] and g["name"] not in refused] or \
                  [g for g in games if kind in g["play"]]
    if not fitting:
        raise NoGame(f"No {kind} challenge in the hat.")
    left = [g for g in fitting if not g["used"]]
    if not left:
        for game in fitting:
            game["used"] = False
        left = fitting
    game = rng.choice([g for g in left if g["when"] != wrong_time] or left)
    game["used"] = True
    return game


# Dealing the players ----------------------------------------------------------------


def pairs(match: dict) -> list[str]:
    """Everyone who faces each other in a match, as "3-8"."""
    out = []
    for i, side in enumerate(match["sides"]):
        for other in match["sides"][i + 1:]:
            out += [f"{min(a, b)}-{max(a, b)}" for a in side for b in other]
    return out


def _sides(kind: str, players: list[int]) -> list[list[int]]:
    if kind == FREE_FOR_ALL:
        return [[p] for p in players]
    players = list(players)
    return [[players.pop() for _ in range(size)] for size in SIDES[kind]]


def deal(players: list[int], games: list[dict], round_so_far: list[dict], met: list[str], late: bool,
         rng: Random) -> list[dict]:
    """One wave: everyone in exactly one match, against people they haven't faced where possible."""
    wave, drawn = shape(len(players), games, rng), []
    for _, kind in wave:
        drawn.append(draw_game(games, kind, drawn, round_so_far + drawn, late, rng))
    best, fewest = None, None
    already = set(met)
    for _ in range(DEALS_TRIED):
        order = rng.sample(players, len(players))
        matches = []
        for (size, kind), game in zip(wave, drawn):
            seated, order = order[:size], order[size:]
            matches.append({"game": dict(game), "kind": kind, "sides": _sides(kind, seated), "judges": [],
                            "votes": {}, "winner": None, "rerolled": False})
        repeats = sum(pair in already for m in matches for pair in pairs(m))
        if fewest is None or repeats < fewest:
            best, fewest = matches, repeats
        if not repeats:
            break
    return best


def players_in(matches: list[dict]) -> list[int]:
    return [p for m in matches for side in m["sides"] for p in side]


def seat_judges(match: dict, matches: list[dict], awake: list[int], times_judged: dict[str, int], rng: Random) -> None:
    """Three judges for a judged match, from people who aren't busy, favoring those who've judged least.

    With fewer than three free it gets none, and the room decides.
    """
    match["judges"], match["votes"] = [], {}
    if not match["game"]["judged"]:
        return
    busy = set(players_in(matches)) | {j for m in matches for j in m["judges"]}
    free = [p for p in awake if p not in busy]
    if len(free) < JUDGES:
        return
    rng.shuffle(free)
    free.sort(key=lambda p: times_judged.get(str(p), 0))
    match["judges"] = free[:JUDGES]


def stand_in(match: dict, matches: list[dict], awake: list[int], rng: Random) -> int | None:
    """Someone free to take a missing player's place: not a judge if it can be helped, never this match's."""
    playing = set(players_in(matches))
    free = [p for p in awake if p not in playing and p not in match["judges"]]
    judging = {j for m in matches for j in m["judges"]}
    choices = [p for p in free if p not in judging] or free
    return rng.choice(choices) if choices else None
