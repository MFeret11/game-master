"""A wave of challenges: dealing it, throwing a game out, stand-ins, judges, winners."""

from __future__ import annotations

from collections import Counter

from .. import clock
from ..party import ActionError
from . import draw
from .document import here, match_at, name_of, names_of, rng, say, spin_again

CLOCK_SECONDS = 5 * 60          # a wave of challenges
LATE_ROUNDS = 2                 # late-night games come out this many rounds before the last


# Before it starts ---------------------------------------------------------------------


def _is_late(night) -> bool:
    return night["round"] >= night["rounds"] - LATE_ROUNDS


def deal_wave(night):
    night.update(vetoed=False, spin=None, phase="games")
    night["matches"] = draw.deal(night["crews"][night["wave"]], night["challenges"], [m["game"] for m in night["earlier"]],
                                 night["met"], _is_late(night), rng)


def names_up(night):
    night.update(phase="names", spin=None)


def _free(night) -> list[int]:
    """Who can be asked to judge or stand in: everyone here, but not someone who was just missing."""
    return [p for p in here(night) if p not in night["missing"]]


def seat_judges(night, match: dict) -> None:
    for judge in match["judges"]:
        night["judged"][str(judge)] -= 1
    draw.seat_judges(match, night["matches"], _free(night), night["judged"], rng)
    for judge in match["judges"]:
        night["judged"][str(judge)] = night["judged"].get(str(judge), 0) + 1


def _swap_game(night, match: dict) -> None:
    refused = match["game"]["name"]
    others = [m["game"] for m in night["matches"] if m is not match]
    match["game"] = dict(draw.draw_game(night["challenges"], match["kind"], others,
                                        others + [m["game"] for m in night["earlier"]], _is_late(night), rng, (refused,)))
    for game in night["challenges"]:
        if game["name"] == refused and refused != match["game"]["name"]:
            game["used"] = False          # back in the hat


def veto(night, match=None):
    if night["vetoed"]:
        raise ActionError("One veto a wave.", "vetoed")
    _swap_game(night, match_at(night, match))
    night["vetoed"] = True
    spin_again(night, match)


def reroll(night, match=None):
    m = match_at(night, match)
    if m["rerolled"]:
        raise ActionError("Re-rolled once already. This one stands.", "rerolled")
    _swap_game(night, m)
    m["rerolled"] = True
    seat_judges(night, m)
    spin_again(night, match)


def stand_in(night, match=None, player=None):
    """This player hasn't shown up: someone free takes their place, and the point if they win."""
    m = match_at(night, match)
    if m["winner"] is not None or player not in [p for side in m["sides"] for p in side]:
        raise ActionError("They aren't playing that one.", "not_playing")
    chosen = draw.stand_in(m, night["matches"], _free(night), rng)
    if chosen is None:
        raise ActionError("Nobody is free to stand in.", "nobody")
    night["missing"].append(player)
    m["sides"] = [[chosen if p == player else p for p in side] for side in m["sides"]]
    night["stood_in"][str(chosen)] = night["stood_in"].get(str(chosen), 0) + 1
    for other in night["matches"]:        # they can't judge and play at once
        if chosen in other["judges"]:
            other["votes"] = {}
            seat_judges(night, other)
    if night["spot"] and night["spot"]["match"] == match:
        night["spot"] = None
    spin_again(night, match, chosen)


def start_clock(night):
    night.update(phase="play", until=clock.now() + CLOCK_SECONDS, spin=None)


# Who won ------------------------------------------------------------------------------


def unsettled(night, match) -> dict:
    m = match_at(night, match)
    if m["winner"] is not None:
        raise ActionError("That one is settled. Undo takes it back.", "settled")
    return m


def won(night, match=None, side=None):
    m = unsettled(night, match)
    if m["judges"]:
        raise ActionError("The judges decide that one.", "judged")
    _win(night, m, side)


def vote(night, match=None, player=None, side=None):
    m = unsettled(night, match)
    if player not in m["judges"]:
        raise ActionError("Only its three judges vote.", "not_judge")
    if str(player) in m["votes"]:
        raise ActionError(f"{name_of(night, player)} has voted.", "voted")
    if not isinstance(side, int) or not 0 <= side < len(m["sides"]):
        raise ActionError("Who won?", "no_side")
    m["votes"][str(player)] = side
    if len(m["votes"]) < len(m["judges"]):
        return
    count = Counter(m["votes"].values()).most_common()
    if len(count) > 1 and count[0][1] == count[1][1]:   # one vote each in a free-for-all: the room decides
        m["judges"], m["votes"] = [], {}
        say(night, f"{m['game']['name']} is a tie. The room decides!")
        return
    _win(night, m, count[0][0])


def _win(night, match: dict, side: int) -> None:
    if not isinstance(side, int) or not 0 <= side < len(match["sides"]):
        raise ActionError("Who won?", "no_side")
    match["winner"] = side
    winners = match["sides"][side]
    night["results"].append({"round": night["round"], "name": match["game"]["name"], "winners": winners,
                             "players": draw.players_in([match])})
    say(night, f"{names_of(night, winners)} won {match['game']['name']}")
    if night["spot"] and night["matches"][night["spot"]["match"]] is match:
        night["spot"] = None
