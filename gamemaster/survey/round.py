"""One round of Household Quarrel, worked out from its moves (the rules; no database).

A round is stored as its moves: a buzz, an answer put up, a strike, a team taking the board.
replay() goes through them and says where the round stands. So Undo is deleting the last move.
"""

from __future__ import annotations

from dataclasses import dataclass, field

ROUND_CHOICES = (3, 4, 5, 6)           # how many rounds a game can have
TEAMS = 2                              # a face-off is one team against the other
MULTIPLIERS = (3, 2)                   # the last round counts triple, the one before double
LONG_GAME, LONG_GAME_FINALE = 6, 4     # six rounds build leads that a triple can't catch
STRIKES_TO_STEAL = 3


@dataclass
class Round:
    phase: str = "faceoff"                 # faceoff, choose, play, steal, over
    buzzed: int | None = None              # first team to buzz on the face-off
    answering: int | None = None           # face-off: the team whose player answers now
    first_answer: tuple | None = None      # face-off: (team, rank) the first player gave; rank None = a miss
    faceoff_winner: int | None = None      # won the face-off: plays or passes
    control: int | None = None             # the team playing the board
    strikes: int = 0
    faceoff_misses: int = 0
    revealed: dict[int, bool] = field(default_factory=dict)   # rank -> True if it scored
    bank: int = 0                          # points up so far, before the multiplier
    winner: int | None = None
    stolen: bool = False                   # the other team stole it
    steal_missed: bool = False


def replay(points: dict[int, int], moves, sudden_death: bool = False) -> Round:
    """The round's state after these moves. points: rank -> points for every answer.

    In sudden death the face-off is the whole round: the #1 answer wins it, and
    the judge marks anything else as a miss.
    """
    r = Round()
    for m in moves:
        kind = m["kind"]
        if kind == "buzz":
            r.buzzed = r.answering = m["team"]
        elif kind == "control":
            r.control, r.phase = m["team"], "play"
            if len(r.revealed) == len(points):
                r.winner, r.phase = r.control, "over"
        elif kind == "reveal":
            r.revealed[m["rank"]] = r.phase != "over"       # after the round: shown, not scored
            if r.phase in ("faceoff", "play"):            # a steal answer wins the bank, adds nothing
                r.bank += points[m["rank"]]
            if r.phase == "faceoff":
                _faceoff_answer(r, m["rank"], points)
                if sudden_death and r.phase == "choose":
                    r.winner = r.control = r.faceoff_winner
                    r.phase = "over"
            elif r.phase == "steal":
                r.winner, r.phase, r.stolen = other_team(r.control), "over", True
            elif r.phase == "play" and len(r.revealed) == len(points):
                r.winner, r.phase = r.control, "over"
        elif kind == "strike":
            if r.phase == "faceoff":
                r.faceoff_misses += 1
                _faceoff_answer(r, None, points)
            elif r.phase == "play":
                r.strikes += 1
                if r.strikes >= STRIKES_TO_STEAL:
                    r.phase = "steal"
            elif r.phase == "steal":
                r.winner, r.phase, r.steal_missed = r.control, "over", True
    return r


def _faceoff_answer(r: Round, rank: int | None, points: dict[int, int]) -> None:
    """The answering face-off player gave this answer (rank None: not on the board).

    The higher-scoring answer wins; answers worth the same points go to the
    player who answered first, as on the show.
    """
    team = r.answering
    if r.first_answer is None:
        if rank == min(points):
            return _won_faceoff(r, team)          # the #1 answer wins on the spot
        r.first_answer = (team, rank)
        r.answering = other_team(team)                # the other player gets a go
        return
    first_team, first_rank = r.first_answer
    if rank is not None and (first_rank is None or points[rank] > points[first_rank]):
        _won_faceoff(r, team)                     # a higher-scoring answer
    elif first_rank is not None:
        _won_faceoff(r, first_team)
    else:
        r.buzzed = r.answering = r.first_answer = None   # both missed: the next pair buzzes


def _won_faceoff(r: Round, team: int) -> None:
    r.faceoff_winner, r.answering, r.phase = team, None, "choose"


def other_team(team: int | None) -> int | None:
    return None if team is None else TEAMS + 1 - team


def multiplier(number: int, rounds: int) -> int:
    """Round `number` of `rounds`: the last ones count more (MULTIPLIERS, from the end)."""
    from_end = rounds - number
    if from_end == 0 and rounds >= LONG_GAME:
        return LONG_GAME_FINALE
    return MULTIPLIERS[from_end] if from_end < len(MULTIPLIERS) else 1
