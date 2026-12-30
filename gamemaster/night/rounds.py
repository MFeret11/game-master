"""From round to round: who's in it, the group game, the break after it."""

from __future__ import annotations

from .. import clock
from ..party import ActionError
from . import draw
from .document import PLAYERS_MIN, TEAM_COLORS, TEAM_NAME_MAX, here, is_group, on_team, plan, rng, say
from .final import awards, finalists
from .matches import count_votes, deal_round

BREAK_SECONDS = 10 * 60
MORE_SECONDS = 5 * 60           # "5 more minutes"
JINGLE_SECONDS = 10             # "Come sit down", at the end of a break: with the built-in jingle...
SONG_SECONDS = 30               # ...or with the group's own song (data/song.mp3)


def next_round(night):
    night["round"] += 1
    night.update(wave=0, matches=[], pick=None, sides=[], spot=None, spin=None, until=None, phase="call",
                 missing=[])
    for p in night["players"]:
        p["out"], p["skip"] = p["skip"], False
    if len(here(night)) < PLAYERS_MIN:   # too few without them: nobody sits out
        for p in night["players"]:
            p["out"] = False
    awake = here(night)
    if len(awake) < draw.SMALLEST:
        raise ActionError("Everyone has gone home.", "too_few")
    order = rng.sample(awake, len(awake))
    night["crews"] = []
    if not is_group(night, night["round"]):
        first = draw.first_half(len(order), night["challenges"], night["kinds"])
        night["crews"] = [order[:first], order[first:]]
    night["roller"] = order[0]


def roll(night):
    """Whoever was called up hits the button: the group game, or the round's challenges."""
    if is_group(night, night["round"]):
        return _draw_group(night)
    deal_round(night)


def next_wave(night):
    """The players and the judges trade places. After the second half, a break."""
    for i, match in enumerate(night["matches"]):
        if draw.all_voted(match):        # tapped just before the TV announced it
            count_votes(night, i)
    if night["wave"] == 0 and any(m["wave"] for m in night["matches"]):
        night.update(wave=1, missing=[], spot=None, spin=None, until=None, opened=None, phase="ready")
    else:
        rest(night)


# A group game -------------------------------------------------------------------------


def _draw_group(night):
    left = [g for g in night["group_games"] if not g["used"]]
    if not left:
        for g in night["group_games"]:
            g["used"] = False
        left = night["group_games"]
    first = night["round"] == plan(night).index(True) + 1
    openers = [g for g in left if g["opener"]] if first else []
    game = rng.choice(openers or left)
    _set_group_game(night, game)
    night["phase"] = "group"


def _set_group_game(night, game: dict) -> None:
    game["used"] = True
    night["pick"] = dict(game)
    teams, count = night["teams"], len(night["teams"])
    players = {t: [p for p in on_team(night, t) if not night["players"][p]["home"]] for t in range(count)}
    if game["sides"] != 2 or count == 2:
        night["sides"] = [{"name": name, "team": t, "players": players[t]} for t, name in enumerate(teams)]
    elif count == 4:                      # two teams each side
        order = rng.sample(range(4), 4)

        def both(pair: list[int]) -> str:     # by their colors, if the names don't fit on a scoreboard
            name = " + ".join(teams[t] for t in pair)
            return name if len(name) <= TEAM_NAME_MAX else " + ".join(TEAM_COLORS[t] for t in pair)

        night["sides"] = [{"name": both(pair), "team": None,
                           "players": [p for t in pair for p in players[t]]} for pair in (order[:2], order[2:])]
    else:                                 # three teams: each one splits across the room
        halves, at = ([], []), 0
        for t in range(count):
            for p in rng.sample(players[t], len(players[t])):
                halves[at % 2].append(p)
                at += 1
        night["sides"] = [{"name": name, "team": None, "players": half}
                          for name, half in zip(("This side", "That side"), halves)]


def choose_group(night, name=""):
    """Instead of drawing: the room already knows what it wants to play."""
    game = next((g for g in night["group_games"] if g["name"] == name), None)
    if not game:
        raise ActionError("That game isn't in the hat.", "no_game")
    _set_group_game(night, game)
    night["phase"] = "group_play"


def side_won(night, side=None):
    def playing(side: dict) -> list[int]:
        return [p for p in side["players"] if not night["players"][p]["out"]]

    if not isinstance(side, int) or not 0 <= side < len(night["sides"]):
        raise ActionError("Who won?", "no_side")
    winners = night["sides"][side]
    night["results"].append({"round": night["round"], "name": night["pick"]["name"], "winners": playing(winners),
                             "players": [p for s in night["sides"] for p in playing(s)], "team": winners["team"]})
    say(night, f"{winners['name']} won {night['pick']['name']}")
    rest(night)


def no_winner(night):
    """A tie, or it fell apart: no points, on with the night."""
    rest(night)


# Breaks -------------------------------------------------------------------------------


def rest(night):
    night.update(phase="rest", until=clock.now() + BREAK_SECONDS, spot=None, spin=None, opened=None)


def more_time(night):
    night["until"] = max(night["until"], clock.now()) + MORE_SECONDS


def call_back(night, song=JINGLE_SECONDS):
    """Skip to the song, which lasts this long."""
    night["until"] = min(night["until"], clock.now() + song)


def rest_over(night):
    """From the TV when its countdown ends. A stale one (someone added five minutes) doesn't count."""
    if night["until"] - clock.now() > 2:
        raise ActionError("Still on a break.", "too_soon")
    if night["round"] >= night["rounds"]:
        night["finalists"], night["awards"] = finalists(night), awards(night)
        night["phase"] = "awards" if night["awards"] else "finalists"
    else:
        next_round(night)
