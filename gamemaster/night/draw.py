"""The draw: who plays what (SPEC §5.4). No database and no screens, only the rules.

A round is a list of matches in two halves: while one half plays, the other half judges,
and then they trade places. A match is a plain dict, because it is saved as JSON with the
rest of the night (document.py):

    wave      the half it's in, 0 or 1
    game      the challenge, a dict from the games list (games_list.py)
    kind      one of SIDES, or FREE_FOR_ALL
    sides     lists of player ids: [[1, 4], [2, 7]] is 1 and 4 against 2 and 7
    judges    player ids, everyone from the other half on some match. Three or more on a
              judged game vote; the others keep an eye on it, and say who won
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
FOUR_ALONE = 0.5          # how often a match of four is a free-for-all, if the half has none yet
SMALLEST, BIGGEST = 2, 6  # players in a match
JUDGES = 3
JUDGED_PER_WAVE = 2       # each takes three judges, and the other matches want one too
PANEL_MOST = 5            # judges voting on one match
WATCHING = 3              # as many as this on a game that isn't judged, before a panel gets bigger
DEALS_TRIED = 40          # how many ways to seat a round are compared, to avoid rematches


class NoGame(Exception):
    """The games list has nothing for this many players."""


# Splitting the players into matches ------------------------------------------------------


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


def _kinds_by_size(games: list[dict], wanted: list[str]) -> dict[int, list[str]]:
    """The kinds of match for each number of players: only wanted ones that the games list has."""
    listed = {kind for game in games for kind in game["play"]} & set(wanted)
    kinds = {size: [k for k in options if k in listed] for size, options in BY_SIZE.items()}
    if FREE_FOR_ALL in listed and not kinds[4]:
        kinds[4] = [FREE_FOR_ALL]
    return kinds


def _fitting_splits(players: int, games: list[dict], wanted: list[str]) -> tuple[int, list[list[int]]]:
    """The splits with the fewest matches of a kind nobody wanted, and how many they have.

    Usually none. But seven people can't all play one against one: then one match has three."""
    good, any_kind = _kinds_by_size(games, wanted), _kinds_by_size(games, list(KINDS))
    possible = [s for s in splits(players) if all(good[size] or any_kind[size] for size in s)]
    if not possible:
        raise NoGame(f"No challenge in the hat works for {players} players.")
    odd = [sum(not good[size] for size in s) for s in possible]
    return min(odd), [s for s, count in zip(possible, odd) if count == min(odd)]


def first_half(players: int, games: list[dict], wanted: list[str]) -> int:
    """How many of them play first, while the rest judge. All of them, if there are too few for two halves.

    About half, but a number that the wanted kinds of match work out for, on both sides."""
    if players < 2 * SMALLEST:
        return players
    best, fewest = players, None
    for first in range(SMALLEST, players - SMALLEST + 1):
        if not players / 3 <= first <= players * 2 / 3:
            continue
        try:
            odd = sum(_fitting_splits(n, games, wanted)[0] for n in (first, players - first))
        except NoGame:
            continue
        # The fewest misfits; then even numbers, so partners work out; then the closest to half.
        score = (odd, first % 2 + (players - first) % 2, abs(2 * first - players), -first)
        if fewest is None or score < fewest:
            best, fewest = first, score
    return best


def shape(players: int, games: list[dict], rng: Random, wanted: list[str] = KINDS) -> list[tuple[int, str]]:
    """Half a round's matches as (how many play, kind), using the wanted kinds the games list has."""
    kinds, any_kind = _kinds_by_size(games, wanted), _kinds_by_size(games, list(KINDS))
    _, possible = _fitting_splits(players, games, wanted)
    sizes = list(rng.choice([s for s in possible if _varied(s)] or possible))
    rng.shuffle(sizes)
    out = [(size, rng.choice(kinds[size] or any_kind[size])) for size in sizes]
    if FREE_FOR_ALL in kinds[4] + kinds[3] and not any(kind == FREE_FOR_ALL for _, kind in out) and rng.random() < FOUR_ALONE:
        for i, (size, _) in enumerate(out):
            if size == 4:
                out[i] = (4, FREE_FOR_ALL)
                break
    return out


# Drawing a game ---------------------------------------------------------------------


def draw_game(games: list[dict], kind: str, wave: list[dict], round_so_far: list[dict], late: bool,
              rng: Random, refused: tuple[str, ...] = (), judged_too: bool | None = None) -> dict:
    """An unplayed game of this kind, marked as used in the list.

    wave: the games this half of the round already has; round_so_far: all the round's.
    refused: names that must not come up again (a veto, a re-roll). judged_too: like the one
    it replaces, if there is one, since the judges are seated. When nothing is left, that and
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
    left = [g for g in left if judged_too in (None, g["judged"])] or left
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


def deal(crews: list[list[int]], games: list[dict], met: list[str], late: bool, rng: Random, wanted: list[str] = KINDS) -> list[dict]:
    """A whole round: everyone in exactly one match, in their half, against people they haven't faced where possible."""
    drawn = []                        # (half, how many play, kind, game)
    for wave, crew in enumerate(crews):
        for size, kind in shape(len(crew), games, rng, wanted) if crew else []:
            game = draw_game(games, kind, [g for w, *_, g in drawn if w == wave], [g for *_, g in drawn], late, rng)
            drawn.append((wave, size, kind, game))
    best, fewest = None, None
    already = set(met)
    for _ in range(DEALS_TRIED):
        orders, matches = [rng.sample(crew, len(crew)) for crew in crews], []
        for wave, size, kind, game in drawn:
            seated, orders[wave] = orders[wave][:size], orders[wave][size:]
            matches.append({"wave": wave, "game": dict(game), "kind": kind, "sides": _sides(kind, seated), "judges": [],
                            "votes": {}, "winner": None, "rerolled": False})
        repeats = sum(pair in already for m in matches for pair in pairs(m))
        if fewest is None or repeats < fewest:
            best, fewest = matches, repeats
        if not repeats:
            break
    return best


def players_in(matches: list[dict]) -> list[int]:
    return [p for m in matches for side in m["sides"] for p in side]


# The judges -------------------------------------------------------------------------


def seat_judges(matches: list[dict], free: list[int], times_judged: dict[int, int], rng: Random) -> None:
    """Everyone who's free judges one of these matches (one half of the round).

    A judged game gets its three first, from whoever has voted least so far; then every match
    gets someone; then the rest spread out. A panel only grows by two, so it can't split evenly.
    With fewer than three left for a judged game, the room decides."""
    free = sorted(rng.sample(free, len(free)), key=lambda p: times_judged.get(p, 0))
    for match in matches:
        match["judges"], match["votes"] = [], {}
    panels, others = [m for m in matches if m["game"]["judged"]], [m for m in matches if not m["game"]["judged"]]
    for match in panels:
        if len(free) >= JUDGES:
            match["judges"], free = free[:JUDGES], free[JUDGES:]
        else:
            others.append(match)      # nobody votes on it: it's watched like the others
    panels = [m for m in panels if m["judges"]]
    while free:
        fewest = min(others, key=lambda m: len(m["judges"]), default=None)
        if fewest and (len(fewest["judges"]) < WATCHING or not panels):
            fewest["judges"].append(free.pop())
        elif len(free) >= 2 and min(len(m["judges"]) for m in panels) < PANEL_MOST:
            min(panels, key=lambda m: len(m["judges"]))["judges"] += [free.pop(), free.pop()]
        elif fewest:
            fewest["judges"].append(free.pop())
        else:
            break                     # left over: the first to stand in for someone


def panel_votes(match: dict) -> bool:
    """Do its judges vote? If not, someone just taps the winner."""
    return match["game"]["judged"] and len(match["judges"]) >= JUDGES


def all_voted(match: dict) -> bool:
    """Is every vote in, and the winner still to be announced?"""
    return panel_votes(match) and match["winner"] is None and len(match["votes"]) >= len(match["judges"])


def someone_else(match: dict, matches: list[dict], awake: list[int], rng: Random, to_play: bool) -> int | None:
    """Someone to take a missing person's place in this match, to play or to judge.

    Someone with nothing to do, or else a judge of another match that has more than one and
    doesn't need them for a vote; then any judge. matches: the ones in this half."""
    busy = set(players_in(matches)) | set(match["judges"])
    judging = {j: m for m in matches for j in m["judges"]}

    def missed(player: int) -> int:
        """How much their match would miss them."""
        m = judging.get(player)
        if m is None:
            return 0
        if panel_votes(m) and len(m["judges"]) == JUDGES:
            return 3
        return 1 if len(m["judges"]) > 1 else 2

    free = [p for p in awake if p not in busy and (to_play or missed(p) < 3)]
    if not free:                      # nobody else left: one of its own judges, if it's to play
        free = [j for j in match["judges"] if j in awake] if to_play else []
    least = min(map(missed, free), default=0)
    return rng.choice([p for p in free if missed(p) == least]) if free else None
