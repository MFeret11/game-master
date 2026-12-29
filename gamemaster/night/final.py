"""The end of the night: the awards, the finalists, the final."""

from __future__ import annotations

from collections import Counter

from ..party import ActionError
from . import draw
from .document import on_team, rng, scores

# An award needs at least this much, and at most this many people sharing it, to be worth a moment.
STREAK_LEAST, DRY_LEAST, JUDGED_LEAST, STOOD_IN_LEAST = 2, 3, 2, 1
AWARD_SHARED_MOST = 3


# The awards ---------------------------------------------------------------------------


def awards(night: dict) -> list[dict]:
    """Handed out before the final: {"name", "why", "players", "team"}, players or a team.

    None of them says who scored most: that would give the finalists away.
    """
    out = []

    def give(name: str, why, counts: dict[int, int], least: int) -> None:
        most = max(counts.values(), default=0)
        winners = [p for p, count in counts.items() if count == most]
        if most >= least and len(winners) <= AWARD_SHARED_MOST:
            out.append({"name": name, "why": why(most), "players": winners, "team": None})

    team_wins = Counter(r["team"] for r in night["results"] if r.get("team") is not None).most_common(2)
    if team_wins and (len(team_wins) == 1 or team_wins[0][1] > team_wins[1][1]):
        team, won = team_wins[0]
        out.append({"name": "Team of the night", "why": f"{won} group game{'s' if won > 1 else ''} won",
                    "players": [], "team": team})
    won = {p: [p in r["winners"] for r in night["results"] if p in r["players"]] for p in range(len(night["players"]))}
    give("Longest dry spell", lambda n: f"{n} rounds without a win",
         {p: _longest(results, False) for p, results in won.items()}, DRY_LEAST)
    give("Longest winning streak", lambda n: f"{n} wins in a row",
         {p: _longest(results, True) for p, results in won.items()}, STREAK_LEAST)
    give("Busiest judge", lambda n: f"judged {n} matches",
         {int(p): count for p, count in night["judged"].items()}, JUDGED_LEAST)
    give("Best stand-in", lambda n: "stood in " + ("once" if n == 1 else "twice" if n == 2 else f"{n} times"),
         {int(p): count for p, count in night["stood_in"].items()}, STOOD_IN_LEAST)
    return out


def _longest(results: list[bool], wanted: bool) -> int:
    best = run = 0
    for won in results:
        run = run + 1 if won == wanted else 0
        best = max(best, run)
    return best


# The final ----------------------------------------------------------------------------


def finalists(night: dict) -> list[int]:
    """The top scorer from each team, and anyone on that team tied with them (SPEC §5.8).

    Someone who went home still counts: with enough points, they can win."""
    points, out = scores(night), []
    for team in range(len(night["teams"])):
        members = on_team(night, team)
        if members:
            best = max(points[p] for p in members)
            top = [p for p in members if points[p] == best]
            out += rng.sample(top, len(top))
    return out


def final_games(night: dict) -> list[str]:
    """Games that suit this many finalists, played or not."""
    kind = "1v1" if len(night["finalists"]) == 2 else draw.FREE_FOR_ALL
    return [g["name"] for g in night["challenges"] if kind in g["play"]]


def final_game(night, name=""):
    game = next((g for g in night["challenges"] if g["name"] == name), None)
    if not game:
        raise ActionError("That game isn't in the hat.", "no_game")
    night["pick"], night["phase"] = dict(game), "final_play"


def final_draw(night):
    choices = final_games(night) or [g["name"] for g in night["challenges"]]
    final_game(night, rng.choice(choices))


def crown(night, player=None):
    if player not in night["finalists"]:
        raise ActionError("Only a finalist can win.", "not_finalist")
    night["champion"], night["phase"] = player, "end"
