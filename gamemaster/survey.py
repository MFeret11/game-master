"""Household Quarrel: two teams guess the most popular answers to a survey question.

The questions are real survey answers: games/survey.yaml (from a research survey),
plus a group's own data/survey.yaml if there is one (see load_questions).

A game is a few rounds, one question each:

    face-off   one player from each team at the front; the judge reads the
               question out, then puts it on the TV (show_question). The first
               to buzz answers, even mid-question. The #1 answer wins the face-off on
               the spot; anything else, and the other player answers: the
               higher answer on the board wins. Both miss, and the next pair
               comes up to buzz. The judge puts up each answer (or a miss);
               the app decides who won.
    choose     the face-off winner plays the board or passes it to the other team.
    play       that team guesses one at a time. Each right answer goes up and
               its points go in the bank; a wrong one is a strike.
    steal      after STRIKES_TO_STEAL strikes the other team talks it over and
               gets ONE guess: on the board, they take the bank (the steal
               answer itself adds nothing); a miss, and the team that played
               keeps it.
    over       the bank (times the round's multiplier) goes to the winner. The
               judge can still put up the answers nobody got, for no points.

The last rounds count double and triple (MULTIPLIERS), or double and quadruple in the
longest game (LONG_GAME_FINALE), and get questions worth the most points. After the last round the
team with the most points wins. A tie goes to sudden death: one more question,
a face-off only, where just the #1 answer counts; the team that says it takes
its points times SUDDEN_DEATH_MULTIPLIER.

Nothing about a round is stored but its moves (survey_move) and whether its
question has been shown: the state is replayed from the moves, so undo is
deleting the last one (a question already shown stays up). Every action is one
transaction that bumps the party version (via party._event), so every screen
redraws and a restart loses nothing.
"""

from __future__ import annotations

import random
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator

from .db import transaction
from .peril import NAME_MAX
from .party import ActionError, _event
from .team_names import TEAM_COLORS, from_other_game

TEAMS = 2                              # a face-off is one team against the other
ROUND_CHOICES = (3, 4, 5, 6)           # how many rounds a game can have
DEFAULT_ROUNDS = 4
MULTIPLIERS = (3, 2)                   # the last round counts triple, the one before double
LONG_GAME, LONG_GAME_FINALE = 6, 4     # six rounds build leads that a triple can't catch
BIG_ROUND_POINTS = 90                  # a double or later round's question is worth at least this much
STRIKES_TO_STEAL = 3
MIN_ANSWERS, MAX_ANSWERS = 4, 8        # the board has 8 slots
SUDDEN_DEATH_MULTIPLIER = 3
MAX_FIX = 1000                         # a score fix bigger than this is a typo


ROOT = Path(__file__).resolve().parent.parent
BANK_FILE = ROOT / "games" / "survey.yaml"      # the repo's questions, always in play
OWN_FILE = "survey.yaml"                         # a group's extra questions, in the data folder


# The question bank ------------------------------------------------------------------


class Question(BaseModel, extra="forbid"):
    question: str = Field(min_length=5)
    answers: dict[str, int]

    @field_validator("answers")
    @classmethod
    def _check_answers(cls, answers: dict[str, int]) -> dict[str, int]:
        if not MIN_ANSWERS <= len(answers) <= MAX_ANSWERS:
            raise ValueError(f"needs {MIN_ANSWERS} to {MAX_ANSWERS} answers")
        points = list(answers.values())
        if any(p < 1 for p in points) or sum(points) > 100:
            raise ValueError("points are out of 100: each at least 1, all of them 100 at most")
        if points != sorted(points, reverse=True):
            raise ValueError("list answers from the most points to the least")
        return answers


def load_bank(path: str | Path, enough: int = max(ROUND_CHOICES) + 1) -> list[Question]:
    """Read and check a question file. Raises ValueError saying what's wrong."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or []
    if not isinstance(raw, list):
        raise ValueError(f"{path}: should be a list of questions")
    bank, seen = [], set()
    for n, item in enumerate(raw, start=1):
        try:
            q = Question.model_validate(item)
        except ValidationError as err:
            first = err.errors()[0]
            where = ".".join(str(p) for p in first["loc"])
            raise ValueError(f"{path}: question {n} ({where}): {first['msg']}") from None
        key = q.question.casefold()
        if key in seen:
            raise ValueError(f"{path}: question {n} is a repeat: {q.question}")
        seen.add(key)
        bank.append(q)
    # By default a file must hold the longest game, plus a sudden-death question.
    if len(bank) < enough:
        raise ValueError(f"{path}: needs at least {enough} questions")
    return bank


def load_questions(data_dir: str | Path) -> list[Question]:
    """Every question the game draws from: a group's own (if any) plus the repo's, no repeats."""
    own = Path(data_dir) / OWN_FILE
    bank = load_bank(own, enough=0) if own.exists() else []
    seen = {q.question.casefold() for q in bank}
    return bank + [q for q in load_bank(BANK_FILE) if q.question.casefold() not in seen]


# A round, replayed from its moves -----------------------------------------------------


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
                r.winner, r.phase, r.stolen = _other(r.control), "over", True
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
        r.answering = _other(team)                # the other player gets a go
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


def multiplier(number: int, rounds: int) -> int:
    """Round `number` of `rounds`: the last ones count more (MULTIPLIERS, from the end)."""
    from_end = rounds - number
    if from_end == 0 and rounds >= LONG_GAME:
        return LONG_GAME_FINALE
    return MULTIPLIERS[from_end] if from_end < len(MULTIPLIERS) else 1


# Setting up ---------------------------------------------------------------------------


def new_game(conn, party_id: int, rounds: int | None = None, fresh_names: bool = False) -> int:
    """A fresh game in setup. Keeps the last game's number of rounds, and the team names unless
    fresh_names (its own, or Peril's if they're newer: see team_names.py)."""
    last = current_game(conn, party_id)
    if rounds is None:
        # The last game's setting, if it's still one of the choices (older games ended
        # early stored fewer rounds).
        rounds = last["rounds"] if last and last["rounds"] in ROUND_CHOICES else DEFAULT_ROUNDS
    _check_rounds(rounds)
    names = list(TEAM_COLORS[:TEAMS]) if fresh_names else next_names(conn, party_id)
    with transaction(conn):
        game_id = conn.execute(
            "INSERT INTO survey_game (party_id, rounds) VALUES (?, ?)", (party_id, rounds)
        ).lastrowid
        for number, name in enumerate(names, start=1):
            conn.execute("INSERT INTO survey_team (game_id, team, name) VALUES (?, ?, ?)", (game_id, number, name))
        _event(conn, party_id, None, "survey_new", "Household Quarrel: a new game")
    return game_id


def set_rounds(conn, party_id: int, rounds: int) -> None:
    game = _game(conn, party_id, "setup")
    _check_rounds(rounds)
    with transaction(conn):
        conn.execute("UPDATE survey_game SET rounds = ? WHERE id = ?", (rounds, game["id"]))
        _event(conn, party_id, None, "survey_rounds", f"Household Quarrel: {rounds} rounds")


def next_names(conn, party_id: int) -> list[str]:
    """The team names a new game would keep."""
    last = current_game(conn, party_id)
    own = [t["name"] for t in teams(conn, last["id"])] if last else list(TEAM_COLORS[:TEAMS])
    return from_other_game(conn, party_id, "survey") or own


def rename_team(conn, party_id: int, team: int, name: str) -> None:
    """Rename a team. Works any time, even mid-game."""
    game = _game(conn, party_id)
    _team_name(conn, game["id"], team)   # checks the team exists
    clean = " ".join((name or "").split())
    if not clean:
        raise ActionError("Give the team a name.", "bad_name")
    if len(clean) > NAME_MAX:
        raise ActionError(f"Keep team names to {NAME_MAX} characters.", "bad_name")
    if any(t["team"] != team and t["name"].casefold() == clean.casefold() for t in teams(conn, game["id"])):
        raise ActionError("The other team already has that name.", "bad_name")
    with transaction(conn):
        conn.execute("UPDATE survey_team SET name = ? WHERE game_id = ? AND team = ?", (clean, game["id"], team))
        _event(conn, party_id, None, "survey_names", f"Household Quarrel: team {team} is now {clean}")


def start(conn, bank: list[Question], party_id: int) -> None:
    game = _game(conn, party_id, "setup")
    with transaction(conn):
        conn.execute("UPDATE survey_game SET status = 'rounds' WHERE id = ?", (game["id"],))
        _add_round(conn, bank, game, 1)
        names = [t["name"] for t in teams(conn, game["id"])]
        _event(conn, party_id, None, "survey_start", "Household Quarrel: " + " vs ".join(names))


# Playing a round ------------------------------------------------------------------------


def buzz(conn, party_id: int, team: int) -> bool:
    """First team in on the face-off. Returns False (and changes nothing) for any later buzz."""
    with transaction(conn):
        game = current_game(conn, party_id)
        if not game or game["status"] != "rounds":
            return False
        name = _team_name(conn, game["id"], team)
        rnd = _current_round(conn, game["id"])
        state = _state(conn, rnd)
        if state.phase != "faceoff" or state.buzzed is not None:
            return False
        _move(conn, rnd["id"], "buzz", team=team)
        _event(conn, party_id, None, "survey_buzz", f"{name} buzzed in")
    return True


def show_question(conn, party_id: int) -> None:
    """The judge has read the question out: put it on the TV. Pressing it again changes nothing."""
    game, rnd, state = _playing(conn, party_id)
    if _question_shown(rnd, state):
        return
    with transaction(conn):
        conn.execute("UPDATE survey_round SET question_shown = 1 WHERE id = ?", (rnd["id"],))
        _event(conn, party_id, None, "survey_question", "The question is up")


def _question_shown(rnd: sqlite3.Row, state: Round) -> bool:
    """Up once the judge shows it, or once the face-off is won, in case they forgot."""
    return bool(rnd["question_shown"]) or state.phase != "faceoff"


def reveal(conn, party_id: int, rank: int) -> None:
    """Put an answer up. Before the round is over it scores; after, it's just shown."""
    game, rnd, state = _playing(conn, party_id)
    answer = conn.execute(
        "SELECT * FROM survey_answer WHERE round_id = ? AND rank = ?", (rnd["id"], rank)
    ).fetchone()
    if not answer:
        raise ActionError("There's no such answer on the board.", "bad_answer")
    if rank in state.revealed:
        raise ActionError("That answer is already up.", "already_up")
    _check_answer_turn(state)
    if rnd["sudden_death"] and rank != 1 and state.phase != "over":
        raise ActionError("Sudden death: only the #1 answer counts. Anything else is a miss.", "sudden_death")
    with transaction(conn):
        _move(conn, rnd["id"], "reveal", rank=rank)
        _event(conn, party_id, None, "survey_reveal", f"#{rank}: {answer['text']}")


def reveal_rest(conn, party_id: int) -> None:
    """After the round: put up every answer nobody got, for no points."""
    game, rnd, state = _playing(conn, party_id)
    if state.phase != "over":
        raise ActionError("Finish the round first.", "wrong_step")
    with transaction(conn):
        for (rank,) in conn.execute("SELECT rank FROM survey_answer WHERE round_id = ? ORDER BY rank", (rnd["id"],)):
            if rank not in state.revealed:
                _move(conn, rnd["id"], "reveal", rank=rank)
        _event(conn, party_id, None, "survey_reveal_rest", "The rest of the board")


def strike(conn, party_id: int) -> None:
    game, rnd, state = _playing(conn, party_id)
    if state.phase == "over":
        raise ActionError("The round is over.", "wrong_step")
    _check_answer_turn(state)
    with transaction(conn):
        _move(conn, rnd["id"], "strike")
        _event(conn, party_id, None, "survey_strike", "Strike")


def _check_answer_turn(state: Round) -> None:
    """Answers and misses go to someone: on the face-off, a player has to have buzzed."""
    if state.phase == "faceoff" and state.answering is None:
        raise ActionError("Nobody's buzzed yet: who was first?", "no_buzz")
    if state.phase == "choose":
        raise ActionError("The face-off is won: play or pass first.", "wrong_step")


def take_control(conn, party_id: int, team: int) -> None:
    """The face-off winner's call: this team plays the board (the winner, or the other team on a pass)."""
    game, rnd, state = _playing(conn, party_id)
    name = _team_name(conn, game["id"], team)
    if state.phase == "faceoff":
        raise ActionError("Finish the face-off first.", "wrong_step")
    if state.phase != "choose":
        raise ActionError("A team is already playing this one.", "wrong_step")
    winner = _team_name(conn, game["id"], state.faceoff_winner)
    said = f"{name} plays" if team == state.faceoff_winner else f"{winner} passes to {name}"
    with transaction(conn):
        _move(conn, rnd["id"], "control", team=team)
        _event(conn, party_id, None, "survey_control", said)


def swap_question(conn, bank: list[Question], party_id: int) -> None:
    """A dud question: swap it for another, before anyone has answered."""
    game, rnd, state = _playing(conn, party_id)
    if _moves(conn, rnd["id"]):
        raise ActionError("Swap a question before anyone answers it.", "wrong_step")
    with transaction(conn):
        old = rnd["question"]
        conn.execute("DELETE FROM survey_round WHERE id = ?", (rnd["id"],))
        _add_round(conn, bank, game, rnd["number"], sudden_death=bool(rnd["sudden_death"]), skip={old.casefold()})
        _event(conn, party_id, None, "survey_swap", "New question")


def next_round(conn, bank: list[Question], party_id: int) -> None:
    """On to the next question, or the final scores after the last one (sudden death on a tie)."""
    game, rnd, state = _playing(conn, party_id)
    if state.phase != "over":
        raise ActionError("Finish this round first.", "wrong_step")
    with transaction(conn):
        if rnd["number"] >= game["rounds"] or rnd["sudden_death"]:
            _end_game(conn, bank, game, party_id, rnd)
        else:
            _add_round(conn, bank, game, rnd["number"] + 1)
            _event(conn, party_id, None, "survey_round", f"Household Quarrel: round {rnd['number'] + 1}")


def finish_early(conn, bank: list[Question], party_id: int) -> None:
    """Parties run late: final scores now, after a finished round (sudden death on a tie)."""
    game, rnd, state = _playing(conn, party_id)
    if state.phase != "over":
        raise ActionError("Finish this round first.", "wrong_step")
    with transaction(conn):
        # The number of rounds stays as set: the next game starts with it again.
        _end_game(conn, bank, game, party_id, rnd)


def _end_game(conn, bank: list[Question], game, party_id: int, rnd) -> None:
    """Final scores, or a sudden-death round if the top teams are tied."""
    totals = scores(conn, game["id"])
    if list(totals.values()).count(max(totals.values())) > 1:
        _add_round(conn, bank, game, rnd["number"] + 1, sudden_death=True)
        _event(conn, party_id, None, "survey_sudden_death", "Household Quarrel: it's a tie! Sudden death")
        return
    conn.execute("UPDATE survey_game SET status = 'done' WHERE id = ?", (game["id"],))
    _event(conn, party_id, None, "survey_done", "Household Quarrel: final scores")


def fix_score(conn, party_id: int, team: int, amount: int) -> None:
    """The judge puts a score right by hand: amount is added (negative: taken away)."""
    game = _game(conn, party_id, "rounds", "done")
    name = _team_name(conn, game["id"], team)
    if not isinstance(amount, int) or not amount or abs(amount) > MAX_FIX:
        raise ActionError("Pick an amount first.", "bad_amount")
    with transaction(conn):
        conn.execute("INSERT INTO survey_fix (game_id, team, delta) VALUES (?, ?, ?)", (game["id"], team, amount))
        _event(conn, party_id, None, "survey_fix", f"Score fixed: {name} {amount:+}")


# Undo ----------------------------------------------------------------------------------------


def undo(conn, party_id: int) -> None:
    """Take back the last thing the judge did."""
    game = _game(conn, party_id)
    with transaction(conn):
        text = _undo_rounds(conn, game)
        _event(conn, party_id, None, "survey_undo", f"Undo: {text}")


def _undo_rounds(conn, game) -> str:
    if game["status"] == "setup":
        if not _game_before(conn, game):
            raise ActionError("Nothing to undo.", "nothing_to_undo")
        # A new game started by mistake: the last one comes back as it was.
        conn.execute("DELETE FROM survey_game WHERE id = ?", (game["id"],))
        return UNDO_NEW_GAME
    if game["status"] == "done":
        # Back to the last round. (After ending early, "End the game here" ends it again.)
        conn.execute("UPDATE survey_game SET status = 'rounds' WHERE id = ?", (game["id"],))
        return "back to the last round"
    rnd = _current_round(conn, game["id"])
    last = conn.execute(
        "SELECT * FROM survey_move WHERE round_id = ? ORDER BY id DESC LIMIT 1", (rnd["id"],)
    ).fetchone()
    if last:
        conn.execute("DELETE FROM survey_move WHERE id = ?", (last["id"],))
        return last["kind"]
    conn.execute("DELETE FROM survey_round WHERE id = ?", (rnd["id"],))
    if rnd["number"] == 1:
        conn.execute("UPDATE survey_game SET status = 'setup' WHERE id = ?", (game["id"],))
        return "back to setup"
    return "back to the last round"


# Reading state -------------------------------------------------------------------------------


def current_game(conn, party_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM survey_game WHERE party_id = ? ORDER BY id DESC LIMIT 1", (party_id,)
    ).fetchone()


def teams(conn, game_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT team, name FROM survey_team WHERE game_id = ? ORDER BY team", (game_id,)).fetchall()


def scores(conn, game_id: int) -> dict[int, int]:
    """Each team's points: every finished round's bank, times its multiplier, to its winner."""
    totals = {t["team"]: 0 for t in teams(conn, game_id)}
    for rnd in conn.execute("SELECT * FROM survey_round WHERE game_id = ? ORDER BY number", (game_id,)):
        state = _state(conn, rnd)
        if state.winner:
            totals[state.winner] += state.bank * rnd["multiplier"]
    for fix in conn.execute("SELECT team, delta FROM survey_fix WHERE game_id = ?", (game_id,)):
        totals[fix["team"]] += fix["delta"]
    return totals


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
        "undo": _undo_words(conn, game),      # what the judge's Undo would do, or None
    }
    if game["status"] in ("rounds", "done"):
        rnd = _current_round(conn, game["id"])
        out["round"] = _round_view(conn, rnd, game["rounds"], secret=True) if rnd else None
    if game["status"] == "done":
        top = max(totals.values())
        out["winners"] = [t for t, s in totals.items() if s == top]
    return out


def card(conn, party_id: int) -> dict | None:
    """The judge's private card: the question on the board with every answer, revealed or not."""
    game = current_game(conn, party_id)
    if not game:
        return None
    rnd = _current_round(conn, game["id"]) if game["status"] == "rounds" else None
    return {"kind": "round", "round": _round_view(conn, rnd, game["rounds"], secret=False)} if rnd else None


def _round_view(conn, rnd, rounds: int, secret: bool) -> dict:
    answers = _answers(conn, rnd["id"])
    state = _state(conn, rnd, answers)
    shown = _question_shown(rnd, state)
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
        "can_swap": not _moves(conn, rnd["id"]),
        "answers": [
            {
                "rank": a["rank"],
                "up": a["rank"] in state.revealed,
                "scored": state.revealed.get(a["rank"], False),
                "text": a["text"] if not secret or a["rank"] in state.revealed else None,
                "points": a["points"] if not secret or a["rank"] in state.revealed else None,
            }
            # Sudden death: the board has only the top answer.
            for a in answers if not rnd["sudden_death"] or a["rank"] == 1
        ],
    }


# Internals -----------------------------------------------------------------------------------


def _game(conn, party_id: int, *statuses: str) -> sqlite3.Row:
    game = current_game(conn, party_id)
    if not game:
        raise ActionError("Start a Household Quarrel game first.", "no_game")
    if statuses and game["status"] not in statuses:
        raise ActionError("That doesn't work right now.", "wrong_step", status=game["status"])
    return game


def _playing(conn, party_id: int):
    """The game, its round on the board and that round's state, or an ActionError."""
    game = _game(conn, party_id, "rounds")
    rnd = _current_round(conn, game["id"])
    return game, rnd, _state(conn, rnd)


def _current_round(conn, game_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM survey_round WHERE game_id = ? ORDER BY number DESC LIMIT 1", (game_id,)
    ).fetchone()


def _answers(conn, round_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM survey_answer WHERE round_id = ? ORDER BY rank", (round_id,)).fetchall()


def _moves(conn, round_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM survey_move WHERE round_id = ? ORDER BY id", (round_id,)).fetchall()


def _state(conn, rnd: sqlite3.Row, answers=None) -> Round:
    answers = answers if answers is not None else _answers(conn, rnd["id"])
    return replay({a["rank"]: a["points"] for a in answers}, _moves(conn, rnd["id"]), bool(rnd["sudden_death"]))


def _move(conn, round_id: int, kind: str, team: int | None = None, rank: int | None = None) -> None:
    conn.execute("INSERT INTO survey_move (round_id, kind, team, rank) VALUES (?, ?, ?, ?)", (round_id, kind, team, rank))


def _add_round(conn, bank: list[Question], game, number: int, sudden_death: bool = False,
               skip: set[str] = frozenset()) -> None:
    """Copy a fresh question into the game: one never played at this party if possible."""
    everything = {r[0].casefold() for r in conn.execute("SELECT question FROM survey_round")}
    this_game = {r[0].casefold() for r in conn.execute(
        "SELECT question FROM survey_round WHERE game_id = ?", (game["id"],))}
    fresh = [q for q in bank if q.question.casefold() not in everything | skip]
    if not fresh:
        # Every question has been played: repeats are fine, just not in the same game.
        fresh = [q for q in bank if q.question.casefold() not in this_game | skip]
    if not fresh:
        raise ActionError("Ran out of questions. Add some to the question file.", "no_questions")
    mult = SUDDEN_DEATH_MULTIPLIER if sudden_death else multiplier(number, game["rounds"])
    if mult > 1 and not sudden_death:   # a small board would leave the last rounds nothing to win
        fresh = [q for q in fresh if sum(q.answers.values()) >= BIG_ROUND_POINTS] or fresh
    q = random.choice(fresh)
    round_id = conn.execute(
        "INSERT INTO survey_round (game_id, number, multiplier, question, sudden_death) VALUES (?, ?, ?, ?, ?)",
        (game["id"], number, mult, q.question, int(sudden_death)),
    ).lastrowid
    for rank, (text, points) in enumerate(q.answers.items(), start=1):
        conn.execute(
            "INSERT INTO survey_answer (round_id, rank, text, points) VALUES (?, ?, ?, ?)",
            (round_id, rank, text, points),
        )


UNDO_NEW_GAME = "back to the game before"
UNDO_WORDS = {"buzz": "cancel the buzz", "reveal": "take that answer down",
              "strike": "that wasn't a miss", "control": "play or pass again"}


def _undo_words(conn, game) -> str | None:
    if game["status"] == "setup":
        return UNDO_NEW_GAME if _game_before(conn, game) else None
    if game["status"] == "done":
        return "back to the last round"
    rnd = _current_round(conn, game["id"])
    moves = _moves(conn, rnd["id"])
    if moves:
        return UNDO_WORDS[moves[-1]["kind"]]
    return "back to the last round" if rnd["number"] > 1 else "back to setup"


def _game_before(conn, game) -> bool:
    return conn.execute("SELECT 1 FROM survey_game WHERE party_id = ? AND id < ?",
                        (game["party_id"], game["id"])).fetchone() is not None


def _other(team: int | None) -> int | None:
    return None if team is None else TEAMS + 1 - team


def _team_name(conn, game_id: int, team) -> str:
    row = conn.execute("SELECT name FROM survey_team WHERE game_id = ? AND team = ?", (game_id, team)).fetchone()
    if not row:
        raise ActionError("There's no such team.", "bad_team")
    return row["name"]


def _check_rounds(rounds) -> None:
    if rounds not in ROUND_CHOICES:
        raise ActionError(f"Pick {', '.join(map(str, ROUND_CHOICES))} rounds.", "bad_rounds")


# Checking a question file from the command line -------------------------------------------------


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] != "check":
        print("usage: python -m gamemaster.survey check path/to/survey.yaml")
        return 2
    try:
        bank = load_bank(argv[1])
    except (OSError, ValueError, yaml.YAMLError) as err:
        print(err)
        return 1
    print(f"{len(bank)} questions, all good.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
