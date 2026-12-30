"""A round of challenges: dealing it, throwing a game out, stand-ins, judges, winners."""

from __future__ import annotations

from collections import Counter

from .. import clock
from ..party import ActionError
from . import draw
from .document import here, match_at, name_of, names_of, on_now, rng, say, spin_again, times_judged
from .draw import all_voted, panel_votes

CLOCK_SECONDS = 5 * 60          # half a round of challenges
LATE_ROUNDS = 2                 # late-night games come out this many rounds before the last


# Before it starts ---------------------------------------------------------------------


def _is_late(night) -> bool:
    return night["round"] >= night["rounds"] - LATE_ROUNDS


def deal_round(night):
    night.update(vetoed=False, spin=None, phase="games")
    night["matches"] = draw.deal(night["crews"], night["challenges"], night["met"], _is_late(night), rng, night["kinds"])


def names_up(night):
    """The games are settled, so it's known who judges what: whoever doesn't play in that half."""
    votes = times_judged(night)
    for wave in range(len(night["crews"])):
        half = [m for m in night["matches"] if m["wave"] == wave]
        playing = draw.players_in(half)
        if half:
            draw.seat_judges(half, [p for p in here(night) if p not in playing], votes, rng)
    night.update(phase="names", spin=None)


def _swap_game(night, match: dict) -> None:
    refused, judged = match["game"]["name"], match["game"]["judged"]
    others = [m for m in night["matches"] if m is not match]
    match["game"] = dict(draw.draw_game(
        night["challenges"], match["kind"], [m["game"] for m in others if m["wave"] == match["wave"]],
        [m["game"] for m in others], _is_late(night), rng, (refused,), judged if match["judges"] else None))
    for game in night["challenges"]:
        if game["name"] == refused and refused != match["game"]["name"]:
            game["used"] = False          # back in the hat


def veto(night, match=None):
    if night["vetoed"]:
        raise ActionError("One veto a round.", "vetoed")
    _swap_game(night, match_at(night, match))
    night["vetoed"] = True
    spin_again(night, match)


def reroll(night, match=None):
    m = _on_now(night, match)
    if m["rerolled"]:
        raise ActionError("Re-rolled once already. This one stands.", "rerolled")
    _swap_game(night, m)
    m["rerolled"] = True
    spin_again(night, match)


def _on_now(night, match) -> dict:
    m = match_at(night, match)
    if m["wave"] != night["wave"]:
        raise ActionError("That one isn't on now.", "not_now")
    return m


def stand_in(night, match=None, player=None):
    """This player or judge hasn't shown up: someone else takes their place, and the point if they win."""
    m = _on_now(night, match)
    judge = player in m["judges"]
    if m["winner"] is not None or not judge and player not in draw.players_in([m]):
        raise ActionError("They aren't in that one.", "not_playing")
    awake = [p for p in here(night) if p not in night["missing"]]   # not someone who was just missing
    chosen = draw.someone_else(m, on_now(night), awake, rng, to_play=not judge)
    if chosen is None and not judge:
        raise ActionError("Nobody is free to stand in.", "nobody")
    night["missing"].append(player)
    left = next((other for other in on_now(night) if chosen in other["judges"]), None)
    if left:                                   # nobody judges twice, or judges and plays at once
        left["judges"].remove(chosen)
        left["votes"].pop(str(chosen), None)
        _drop_votes(left)
    if judge:
        m["votes"].pop(str(player), None)
        at = m["judges"].index(player)
        m["judges"][at:at + 1] = [] if chosen is None else [chosen]
        say(night, f"{name_of(night, chosen)} judges {m['game']['name']}" if chosen is not None
            else f"{m['game']['name']} has one judge less")
        _drop_votes(m)
        return
    m["sides"] = [[chosen if p == player else p for p in side] for side in m["sides"]]
    night["stood_in"][str(chosen)] = night["stood_in"].get(str(chosen), 0) + 1
    if night["spot"] and night["spot"]["match"] == match:
        night["spot"] = None
    spin_again(night, match, chosen)


def start_clock(night):
    night.update(phase="play", until=clock.now() + CLOCK_SECONDS, spin=None)


# Who won ------------------------------------------------------------------------------


def unsettled(night, match) -> dict:
    m = _on_now(night, match)
    if m["winner"] is not None:
        raise ActionError("That one is settled. Undo takes it back.", "settled")
    return m


def won(night, match=None, side=None):
    m = unsettled(night, match)
    if panel_votes(m):
        raise ActionError("The judges decide that one.", "judged")
    _win(night, m, side)


def vote(night, match=None, player=None, side=None):
    m = unsettled(night, match)
    if not panel_votes(m) or player not in m["judges"]:
        raise ActionError("Only its judges vote.", "not_judge")
    if str(player) in m["votes"]:
        raise ActionError(f"{name_of(night, player)} has voted.", "voted")
    if not isinstance(side, int) or not 0 <= side < len(m["sides"]):
        raise ActionError("Who won?", "no_side")
    m["votes"][str(player)] = side


def _drop_votes(m: dict) -> None:
    if not panel_votes(m):               # it lost a judge, and two aren't a panel: someone taps the winner
        m["votes"] = {}


def count_votes(night, match=None):
    """Every vote is in, and the TV has said so for a moment (server.py waits): who won?"""
    m = match_at(night, match)
    if not all_voted(m):
        raise ActionError("Not everyone has voted.", "not_yet")
    count = Counter(m["votes"].values()).most_common()
    if len(count) > 1 and count[0][1] == count[1][1]:   # the room decides
        _keep_votes(night, m, None)
        m["judges"], m["votes"] = [], {}
        say(night, f"{m['game']['name']} is a tie. The room decides!")
        return
    _keep_votes(night, m, count[0][0])
    _win(night, m, count[0][0])


def _keep_votes(night, m: dict, winner: int | None) -> None:
    night["ballots"].append({"round": night["round"], "name": m["game"]["name"], "sides": m["sides"],
                             "votes": dict(m["votes"]), "winner": winner})


def _win(night, match: dict, side: int) -> None:
    if not isinstance(side, int) or not 0 <= side < len(match["sides"]):
        raise ActionError("Who won?", "no_side")
    match["winner"] = side
    winners = match["sides"][side]
    night["results"].append({"round": night["round"], "name": match["game"]["name"], "winners": winners,
                             "players": draw.players_in([match]), "judges": [int(j) for j in match["votes"]]})
    say(night, f"{names_of(night, winners)} won {match['game']['name']}")
    if night["spot"] and night["matches"][night["spot"]["match"]] is match:
        night["spot"] = None
