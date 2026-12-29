"""What the screens are sent: view() for all of them, card() for the judge only."""

from __future__ import annotations

from .game import next_names
from .round import ROUND_CHOICES, STRIKES_TO_STEAL, multiplier
from .store import answers_of, current_game, current_round, moves_of, question_shown, scores, state_of, teams
from .undo import undo_words


def view(conn, party_id: int) -> dict | None:
    """What every screen draws. The question and each answer are only in it once they're up."""
    game = current_game(conn, party_id)
    if not game:
        return None
    totals = scores(conn, game["id"])
    out = {
        "id": game["id"],
        "status": game["status"],
        "rounds": game["rounds"],
        "round_choices": list(ROUND_CHOICES),
        "finale": multiplier(game["rounds"], game["rounds"]),   # what the last round counts: 3 or 4 times
        "teams": [{"team": t["team"], "name": t["name"], "score": totals[t["team"]]} for t in teams(conn, game["id"])],
        "next_names": next_names(conn, party_id),
        "round": None,
        "winners": [],
        "undo": undo_words(conn, game),      # what the judge's Undo would do, or None
    }
    if game["status"] in ("rounds", "done"):
        rnd = current_round(conn, game["id"])
        out["round"] = _round_view(conn, rnd, game["rounds"], secret=True) if rnd else None
    if game["status"] == "done":
        top = max(totals.values())
        out["winners"] = [t for t, s in totals.items() if s == top]
    return out


def card(conn, party_id: int) -> dict | None:
    """The judge's private card: the question, and every answer, revealed or not.

    The answers wait until the question has been read out (it's on the TV, or someone has
    buzzed), so the judge can't read one out by accident."""
    game = current_game(conn, party_id)
    if not game:
        return None
    rnd = current_round(conn, game["id"]) if game["status"] == "rounds" else None
    return {"kind": "round", "round": _round_view(conn, rnd, game["rounds"], secret=False)} if rnd else None


def _round_view(conn, rnd, rounds: int, secret: bool) -> dict:
    answers = answers_of(conn, rnd["id"])
    state = state_of(conn, rnd, answers)
    shown = question_shown(rnd, state)
    started = bool(moves_of(conn, rnd["id"]))
    sees_all = not secret and (shown or started)
    return {
        "number": rnd["number"],
        "of": rounds,
        "multiplier": rnd["multiplier"],
        "sudden_death": bool(rnd["sudden_death"]),
        "question": rnd["question"] if shown or not secret else None,
        "question_shown": shown,
        "phase": state.phase,
        "buzzed": state.buzzed,
        "answering": state.answering,
        # On the face-off's second answer: the rank to beat (None: the first player missed).
        "to_beat": state.first_answer[1] if state.first_answer else None,
        "second_answer": state.first_answer is not None,
        "faceoff_winner": state.faceoff_winner,
        "control": state.control,
        "strikes": state.strikes,
        "faceoff_misses": state.faceoff_misses,
        "bank": state.bank,
        "pot": state.bank * rnd["multiplier"],
        "winner": state.winner,
        "stolen": state.stolen,
        "steal_missed": state.steal_missed,
        "strikes_to_steal": STRIKES_TO_STEAL,
        "can_swap": not started,
        "answers": [
            {
                "rank": a["rank"],
                "up": a["rank"] in state.revealed,
                "scored": state.revealed.get(a["rank"], False),
                "text": a["text"] if sees_all or a["rank"] in state.revealed else None,
                "points": a["points"] if sees_all or a["rank"] in state.revealed else None,
            }
            # Sudden death: the board has only the top answer.
            for a in answers if not rnd["sudden_death"] or a["rank"] == 1
        ],
    }
