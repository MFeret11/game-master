"""Household Quarrel: two teams guess the most popular answers to a survey question.

The questions are written best guesses (games/survey.yaml), not a real survey.

A game is a few rounds, one question each, then an optional bonus round:

    face-off   one player from each team at the front; the question is read,
               the first to buzz answers. The judge puts up any answers given
               (or a strike for a miss), then picks the team that plays.
    play       that team guesses one at a time. Each right answer goes up and
               its points go in the bank; a wrong one is a strike.
    steal      after STRIKES_TO_STEAL strikes the other team talks it over and
               gets ONE guess: on the board, they take the bank; a miss, and
               the team that played keeps it.
    over       the bank (times the round's multiplier) goes to the winner. The
               judge can still put up the answers nobody got, for no points.

The last rounds count double and triple (MULTIPLIERS). After the last round the
team with the most points wins, and can go for the bonus round: two players
from that team each answer BONUS_QUESTIONS questions against the clock (the
second one out of the room while the first plays), and together they need
BONUS_TARGET points. The judge taps each answer on the judge's card as it's
said; the TV reveals them one at a time after the clock.

Nothing about a round is stored but its moves (survey_move): the state is
replayed from them, so undo is deleting the last move. Every action is one
transaction that bumps the party version (via party._event), so every screen
redraws and a restart loses nothing.
"""

from __future__ import annotations

import random
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator

from .db import transaction
from .peril import NAME_MAX, TEAM_COLORS
from .party import ActionError, _event

TEAMS = 2                              # a face-off is one team against the other
ROUND_CHOICES = (3, 4, 5, 6)           # how many rounds a game can have
DEFAULT_ROUNDS = 4
MULTIPLIERS = (3, 2)                   # the last round counts triple, the one before double
STRIKES_TO_STEAL = 3
MIN_ANSWERS, MAX_ANSWERS = 4, 8        # the board has 8 slots
BONUS_QUESTIONS = 5
BONUS_SECONDS = {1: 20, 2: 25}         # the second player gets longer (they can't repeat answers)
BONUS_TARGET = 200

now = time.time                        # swapped out in tests

ROOT = Path(__file__).resolve().parent.parent
BANK_FILE = ROOT / "games" / "survey.yaml"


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


def load_bank(path: str | Path) -> list[Question]:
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
    if len(bank) < DEFAULT_ROUNDS + BONUS_QUESTIONS:
        raise ValueError(f"{path}: needs at least {DEFAULT_ROUNDS + BONUS_QUESTIONS} questions")
    return bank


def bank_path(data_dir: str | Path) -> Path:
    """A group's own questions in data/survey.yaml, if there are any; otherwise the repo's."""
    own = Path(data_dir) / "survey.yaml"
    return own if own.exists() else BANK_FILE


# A round, replayed from its moves -----------------------------------------------------


@dataclass
class Round:
    phase: str = "faceoff"                 # faceoff, play, steal, over
    buzzed: int | None = None              # first team to buzz on the face-off
    control: int | None = None             # the team playing the board
    strikes: int = 0
    faceoff_misses: int = 0
    revealed: dict[int, bool] = field(default_factory=dict)   # rank -> True if it scored
    bank: int = 0                          # points up so far, before the multiplier
    winner: int | None = None
    stolen: bool = False                   # the other team stole it
    steal_missed: bool = False


def replay(points: dict[int, int], moves) -> Round:
    """The round's state after these moves. points: rank -> points for every answer."""
    r = Round()
    for m in moves:
        kind = m["kind"]
        if kind == "buzz":
            r.buzzed = m["team"]
        elif kind == "control":
            r.control, r.phase = m["team"], "play"
            if len(r.revealed) == len(points):
                r.winner, r.phase = r.control, "over"
        elif kind == "reveal":
            scores = r.phase != "over"
            r.revealed[m["rank"]] = scores
            if scores:
                r.bank += points[m["rank"]]
            if r.phase == "steal":
                r.winner, r.phase, r.stolen = _other(r.control), "over", True
            elif r.phase == "play" and len(r.revealed) == len(points):
                r.winner, r.phase = r.control, "over"
        elif kind == "strike":
            if r.phase == "faceoff":
                r.faceoff_misses += 1
            elif r.phase == "play":
                r.strikes += 1
                if r.strikes >= STRIKES_TO_STEAL:
                    r.phase = "steal"
            elif r.phase == "steal":
                r.winner, r.phase, r.steal_missed = r.control, "over", True
    return r


def multiplier(number: int, rounds: int) -> int:
    """Round `number` of `rounds`: the last ones count more (MULTIPLIERS, from the end)."""
    from_end = rounds - number
    return MULTIPLIERS[from_end] if from_end < len(MULTIPLIERS) else 1


# Setting up ---------------------------------------------------------------------------


def new_game(conn, party_id: int, rounds: int | None = None) -> int:
    """A fresh game in setup. Keeps the last game's team names and number of rounds."""
    last = current_game(conn, party_id)
    if rounds is None:
        # The last game's setting, if it's still one of the choices (older games ended
        # early stored fewer rounds).
        rounds = last["rounds"] if last and last["rounds"] in ROUND_CHOICES else DEFAULT_ROUNDS
    _check_rounds(rounds)
    names = [t["name"] for t in teams(conn, last["id"])] if last else []
    names = names or list(TEAM_COLORS[:TEAMS])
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
        _add_rounds(conn, bank, game, "main", [1])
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
        state = _state(conn, rnd["id"])
        if state.phase != "faceoff" or state.buzzed is not None:
            return False
        _move(conn, rnd["id"], "buzz", team=team)
        _event(conn, party_id, None, "survey_buzz", f"{name} buzzed in")
    return True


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
    with transaction(conn):
        _move(conn, rnd["id"], "strike")
        _event(conn, party_id, None, "survey_strike", "Strike")


def take_control(conn, party_id: int, team: int) -> None:
    """The face-off is decided: this team plays the board."""
    game, rnd, state = _playing(conn, party_id)
    name = _team_name(conn, game["id"], team)
    if state.phase != "faceoff":
        raise ActionError("A team is already playing this one.", "wrong_step")
    with transaction(conn):
        _move(conn, rnd["id"], "control", team=team)
        _event(conn, party_id, None, "survey_control", f"{name} plays")


def swap_question(conn, bank: list[Question], party_id: int) -> None:
    """A dud question: swap it for another, before anyone has answered."""
    game, rnd, state = _playing(conn, party_id)
    if _moves(conn, rnd["id"]):
        raise ActionError("Swap a question before anyone answers it.", "wrong_step")
    with transaction(conn):
        old = rnd["question"]
        conn.execute("DELETE FROM survey_round WHERE id = ?", (rnd["id"],))
        _add_rounds(conn, bank, game, "main", [rnd["number"]], skip={old.casefold()})
        _event(conn, party_id, None, "survey_swap", "New question")


def next_round(conn, bank: list[Question], party_id: int) -> None:
    """On to the next question, or the final scores after the last one."""
    game, rnd, state = _playing(conn, party_id)
    if state.phase != "over":
        raise ActionError("Finish this round first.", "wrong_step")
    with transaction(conn):
        if rnd["number"] >= game["rounds"]:
            conn.execute("UPDATE survey_game SET status = 'done' WHERE id = ?", (game["id"],))
            _event(conn, party_id, None, "survey_done", "Household Quarrel: final scores")
        else:
            _add_rounds(conn, bank, game, "main", [rnd["number"] + 1])
            _event(conn, party_id, None, "survey_round", f"Household Quarrel: round {rnd['number'] + 1}")


def finish_early(conn, party_id: int) -> None:
    """Parties run late: final scores now, after a finished round."""
    game, rnd, state = _playing(conn, party_id)
    if state.phase != "over":
        raise ActionError("Finish this round first.", "wrong_step")
    with transaction(conn):
        # The number of rounds stays as set: the next game starts with it again.
        conn.execute("UPDATE survey_game SET status = 'done' WHERE id = ?", (game["id"],))
        _event(conn, party_id, None, "survey_done", "Household Quarrel: final scores")


# The bonus round ---------------------------------------------------------------------------
#
# For each player:
#   readyN   the TV says who's up (player 2 waits out of the room during player 1)
#   clockN   the clock runs; the judge reads each question out loud and taps
#            what the player said on the judge's card (or "Not on the board").
#            The TV only shows which question they're on, never the answers.
#            All five in, and it moves on by itself.
#   judgeN   the answers are revealed one at a time (bonus_shown counts them).
#            A question with no answer recorded (the clock ran out) is scored
#            right there instead. After player 1's last, the TV stays on their
#            total until the judge brings in player 2 (bonus_next).


def start_bonus(conn, bank: list[Question], party_id: int, team: int) -> None:
    game = _game(conn, party_id, "done")
    name = _team_name(conn, game["id"], team)
    with transaction(conn):
        conn.execute("DELETE FROM survey_round WHERE game_id = ? AND kind = 'bonus'", (game["id"],))
        _add_rounds(conn, bank, game, "bonus", list(range(1, BONUS_QUESTIONS + 1)))
        conn.execute(
            "UPDATE survey_game SET status = 'bonus', bonus_team = ?, bonus_phase = 'ready1', bonus_clock_at = NULL,"
            " bonus_shown = 0 WHERE id = ?",
            (team, game["id"]),
        )
        _event(conn, party_id, None, "survey_bonus", f"Bonus round: {name}")


def bonus_clock(conn, party_id: int) -> None:
    """Start the player's clock."""
    game = _game(conn, party_id, "bonus")
    nxt = {"ready1": "clock1", "ready2": "clock2"}.get(game["bonus_phase"])
    if not nxt:
        raise ActionError("The clock is already going.", "wrong_step")
    with transaction(conn):
        conn.execute("UPDATE survey_game SET bonus_phase = ?, bonus_clock_at = ? WHERE id = ?", (nxt, now(), game["id"]))
        _event(conn, party_id, None, "survey_bonus_clock", f"Bonus round: player {nxt[-1]}, go!")


def bonus_stop(conn, party_id: int) -> None:
    """Time's up (or they're done early): on to revealing their answers."""
    game = _game(conn, party_id, "bonus")
    phase = game["bonus_phase"]
    if phase not in ("clock1", "clock2"):
        raise ActionError("The clock isn't running.", "wrong_step")
    with transaction(conn):
        _set_bonus(conn, game["id"], f"judge{phase[-1]}", shown=0)
        _event(conn, party_id, None, "survey_bonus_judge", "Bonus round: let's see the answers")


def bonus_pick(conn, party_id: int, rank: int | None) -> None:
    """What the player said for the question they're on: this answer (rank), or nothing on the board (None).

    During the clock it's the next question without an answer; after it, the
    next one to reveal (if no answer was recorded in time), and it shows at once.
    """
    game = _game(conn, party_id, "bonus")
    phase = game["bonus_phase"]
    if phase not in ("clock1", "clock2", "judge1", "judge2"):
        raise ActionError("Start the clock first.", "wrong_step")
    player = int(phase[-1])
    picks = _bonus_picks(conn, game["id"])
    rounds = _rounds(conn, game["id"], "bonus")
    if phase.startswith("clock"):
        rnd = next((r for r in rounds if (r["id"], player) not in picks), None)
    else:
        rnd = rounds[game["bonus_shown"]] if game["bonus_shown"] < len(rounds) else None
        if rnd is not None and (rnd["id"], player) in picks:
            raise ActionError("That one's answer is in: reveal it.", "already_picked")
    if rnd is None:
        raise ActionError("Every answer is in.", "wrong_step")
    answer = None
    if rank is not None:
        answer = conn.execute(
            "SELECT * FROM survey_answer WHERE round_id = ? AND rank = ?", (rnd["id"], rank)
        ).fetchone()
        if not answer:
            raise ActionError("There's no such answer.", "bad_answer")
        if player == 2 and picks.get((rnd["id"], 1), "none") == rank:
            raise ActionError("Player 1 already said that one.", "repeat_answer")
    with transaction(conn):
        _move(conn, rnd["id"], "pick", rank=rank, player=player)
        if phase.startswith("clock"):
            if sum((r["id"], player) in picks for r in rounds) + 1 == len(rounds):
                _set_bonus(conn, game["id"], f"judge{player}", shown=0)   # all five in: stop the clock
            _event(conn, party_id, None, "survey_bonus_pick", f"Bonus round: player {player} answered")
        else:
            _show_next(conn, game, player)
            said = f"{answer['text']}, {answer['points']}" if answer else "not on the board"
            _event(conn, party_id, None, "survey_bonus_pick", f"Bonus round: {said}")


def bonus_reveal(conn, party_id: int) -> None:
    """Reveal the next answer the judge recorded during the clock."""
    game = _game(conn, party_id, "bonus")
    phase = game["bonus_phase"]
    if phase not in ("judge1", "judge2"):
        raise ActionError("Reveal after the clock.", "wrong_step")
    player = int(phase[-1])
    rounds = _rounds(conn, game["id"], "bonus")
    if game["bonus_shown"] >= len(rounds):
        raise ActionError("They're all up.", "wrong_step")
    rnd = rounds[game["bonus_shown"]]
    if (rnd["id"], player) not in _bonus_picks(conn, game["id"]):
        raise ActionError("No answer for this one yet: pick what they said.", "no_answer")
    with transaction(conn):
        _show_next(conn, game, player)
        _event(conn, party_id, None, "survey_bonus_reveal", f"Bonus round: answer {rnd['number']}")


def bonus_next(conn, party_id: int) -> None:
    """Player 1's answers are all up: on to player 2 (their answers get covered)."""
    game = _game(conn, party_id, "bonus")
    if game["bonus_phase"] != "judge1" or game["bonus_shown"] < BONUS_QUESTIONS:
        raise ActionError("Reveal all of player 1's answers first.", "wrong_step")
    with transaction(conn):
        _set_bonus(conn, game["id"], "ready2", shown=0)
        _event(conn, party_id, None, "survey_bonus_next", "Bonus round: player 2")


def _show_next(conn, game, player: int) -> None:
    """One more answer revealed. After player 1's last, the TV stays on their total
    until bonus_next; after player 2's last, the round is over."""
    shown = game["bonus_shown"] + 1
    if shown >= BONUS_QUESTIONS and player == 2:
        _set_bonus(conn, game["id"], "over", shown=0)
    else:
        _set_bonus(conn, game["id"], game["bonus_phase"], shown=shown)


def _set_bonus(conn, game_id: int, phase: str, shown: int) -> None:
    conn.execute("UPDATE survey_game SET bonus_phase = ?, bonus_shown = ? WHERE id = ?", (phase, shown, game_id))


# Undo ----------------------------------------------------------------------------------------


def undo(conn, party_id: int) -> None:
    """Take back the last thing the judge did."""
    game = _game(conn, party_id)
    with transaction(conn):
        text = _undo_bonus(conn, game) if game["bonus_phase"] else _undo_rounds(conn, game)
        _event(conn, party_id, None, "survey_undo", f"Undo: {text}")


def _undo_rounds(conn, game) -> str:
    if game["status"] == "setup":
        raise ActionError("Nothing to undo.", "nothing_to_undo")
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
    if rnd["number"] == 1:
        raise ActionError("Nothing to undo.", "nothing_to_undo")
    conn.execute("DELETE FROM survey_round WHERE id = ?", (rnd["id"],))
    return "back to the last round"


def _undo_bonus(conn, game) -> str:
    """Bonus round undo, one step at a time back through reveals, picks and clocks."""
    phase, shown, game_id = game["bonus_phase"], game["bonus_shown"], game["id"]

    def last_pick(player: int):
        return conn.execute(
            "SELECT m.* FROM survey_move m JOIN survey_round r ON r.id = m.round_id"
            " WHERE r.game_id = ? AND m.kind = 'pick' AND m.player = ? ORDER BY m.id DESC LIMIT 1",
            (game_id, player),
        ).fetchone()

    if phase == "ready1":
        conn.execute("DELETE FROM survey_round WHERE game_id = ? AND kind = 'bonus'", (game_id,))
        conn.execute(
            "UPDATE survey_game SET status = 'done', bonus_team = NULL, bonus_phase = NULL, bonus_clock_at = NULL,"
            " bonus_shown = 0 WHERE id = ?",
            (game_id,),
        )
        return "no bonus round"
    if phase in ("ready2", "over"):
        # Back to the last reveal of the player before.
        if phase == "ready2":
            _set_bonus(conn, game_id, "judge1", shown=BONUS_QUESTIONS)      # player 1's total, all up
        else:
            _set_bonus(conn, game_id, "judge2", shown=BONUS_QUESTIONS - 1)
        return "last reveal"
    player = int(phase[-1])
    if phase.startswith("judge") and shown > 0:
        _set_bonus(conn, game_id, phase, shown=shown - 1)
        return "last reveal"
    if phase.startswith("judge"):
        _set_bonus(conn, game_id, f"clock{player}", shown=0)   # back to the (finished) clock
        return "back to the clock"
    pick = last_pick(player)
    if pick:
        conn.execute("DELETE FROM survey_move WHERE id = ?", (pick["id"],))
        return "last answer"
    conn.execute("UPDATE survey_game SET bonus_phase = ?, bonus_clock_at = NULL WHERE id = ?", (f"ready{player}", game_id))
    return "clock reset"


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
    for rnd in _rounds(conn, game_id, "main"):
        state = _state(conn, rnd["id"])
        if state.winner:
            totals[state.winner] += state.bank * rnd["multiplier"]
    return totals


def view(conn, party_id: int) -> dict | None:
    """What every screen draws. An answer's words and points are only in it once it's up."""
    game = current_game(conn, party_id)
    if not game:
        return None
    totals = scores(conn, game["id"])
    out = {
        "id": game["id"],
        "status": game["status"],
        "rounds": game["rounds"],
        "round_choices": list(ROUND_CHOICES),
        "teams": [{"team": t["team"], "name": t["name"], "score": totals[t["team"]]} for t in teams(conn, game["id"])],
        "round": None,
        "bonus": None,
        "winners": [],
        "can_undo": _can_undo(conn, game),
    }
    if game["status"] in ("rounds", "done", "bonus"):
        rnd = _current_round(conn, game["id"])
        out["round"] = _round_view(conn, rnd, game["rounds"], secret=True) if rnd else None
    if game["status"] in ("done", "bonus"):
        top = max(totals.values())
        out["winners"] = [t for t, s in totals.items() if s == top]
    if game["status"] == "bonus":
        out["bonus"] = _bonus_view(conn, game, secret=True)
    return out


def card(conn, party_id: int) -> dict | None:
    """The judge's private card: the question on the board with every answer, revealed or not."""
    game = current_game(conn, party_id)
    if not game:
        return None
    if game["status"] == "bonus":
        return {"kind": "bonus", "bonus": _bonus_view(conn, game, secret=False)}
    rnd = _current_round(conn, game["id"]) if game["status"] == "rounds" else None
    return {"kind": "round", "round": _round_view(conn, rnd, game["rounds"], secret=False)} if rnd else None


def _round_view(conn, rnd, rounds: int, secret: bool) -> dict:
    answers = _answers(conn, rnd["id"])
    state = _state(conn, rnd["id"], answers)
    return {
        "number": rnd["number"],
        "of": rounds,
        "multiplier": rnd["multiplier"],
        "question": rnd["question"],
        "phase": state.phase,
        "buzzed": state.buzzed,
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
            for a in answers
        ],
    }


def _bonus_view(conn, game, secret: bool) -> dict:
    """The bonus round. On the TV (secret), an answer shows only once it's revealed:
    player 1's are covered while player 2 plays, and the player's own stay covered
    during the clock and until each one's reveal."""
    phase, shown = game["bonus_phase"], game["bonus_shown"]
    picks = _bonus_picks(conn, game["id"])
    player = int(phase[-1]) if phase[-1].isdigit() else None
    rounds = _rounds(conn, game["id"], "bonus")

    def visible(p: int, number: int) -> bool:
        if not secret or phase == "over":
            return True
        if p == 1 and phase in ("ready2", "clock2"):
            return False
        if p == player and phase.startswith("clock"):
            return False
        if p == player and phase.startswith("judge"):
            return number <= shown
        return True

    # The question being answered (during the clock) or revealed next (after it).
    answering = next((r["number"] for r in rounds if (r["id"], player) not in picks), None) \
        if phase.startswith("clock") else None
    scoring = shown + 1 if phase.startswith("judge") and shown < len(rounds) else None

    questions, total = [], 0
    for rnd in rounds:
        answers = _answers(conn, rnd["id"])
        by_rank = {a["rank"]: a for a in answers}
        said = {}
        for p in (1, 2):
            if (rnd["id"], p) not in picks:
                said[p] = None
                continue
            a = by_rank.get(picks[(rnd["id"], p)])
            pts = a["points"] if a else 0
            # Player 1's points still count on screen while their answers are covered.
            if visible(p, rnd["number"]) or (p == 1 and phase in ("ready2", "clock2")):
                total += pts
            if visible(p, rnd["number"]):
                said[p] = {"rank": a["rank"] if a else None, "text": a["text"] if a else None, "points": pts}
            else:
                said[p] = {"rank": None, "text": None, "points": None}   # an answer is in, covered
        picked_now = player is not None and (rnd["id"], player) in picks
        # Answer choices: always on the judge's card; on the TV only to score a
        # question nobody answered in time (the clock is over by then).
        show_answers = not secret or (scoring == rnd["number"] and not picked_now)
        questions.append({
            "number": rnd["number"],
            "question": rnd["question"],
            "said": said,
            "picked": picked_now,
            "answers": [{"rank": a["rank"], "text": a["text"], "points": a["points"]} for a in answers]
            if show_answers else None,
        })
    clock_player = player if phase.startswith("clock") else None
    return {
        "team": game["bonus_team"],
        "phase": phase,
        "target": BONUS_TARGET,
        "questions": questions,
        "answering": answering,
        "scoring": scoring,
        "player": player,
        "total": total,
        "won": phase == "over" and total >= BONUS_TARGET,
        "seconds": BONUS_SECONDS,
        "seconds_left": max(BONUS_SECONDS[clock_player] - (now() - game["bonus_clock_at"]), 0)
        if clock_player else None,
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
    return game, rnd, _state(conn, rnd["id"])


def _current_round(conn, game_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM survey_round WHERE game_id = ? AND kind = 'main' ORDER BY number DESC LIMIT 1", (game_id,)
    ).fetchone()


def _rounds(conn, game_id: int, kind: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM survey_round WHERE game_id = ? AND kind = ? ORDER BY number", (game_id, kind)
    ).fetchall()


def _answers(conn, round_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM survey_answer WHERE round_id = ? ORDER BY rank", (round_id,)).fetchall()


def _moves(conn, round_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM survey_move WHERE round_id = ? ORDER BY id", (round_id,)).fetchall()


def _state(conn, round_id: int, answers=None) -> Round:
    answers = answers if answers is not None else _answers(conn, round_id)
    return replay({a["rank"]: a["points"] for a in answers}, _moves(conn, round_id))


def _move(conn, round_id: int, kind: str, team: int | None = None, rank: int | None = None,
          player: int | None = None) -> None:
    conn.execute(
        "INSERT INTO survey_move (round_id, kind, team, rank, player) VALUES (?, ?, ?, ?, ?)",
        (round_id, kind, team, rank, player),
    )


def _bonus_picks(conn, game_id: int) -> dict[tuple[int, int], int | None]:
    """(round id, player) -> the rank they matched, or None for nothing on the board."""
    rows = conn.execute(
        "SELECT m.round_id, m.player, m.rank FROM survey_move m JOIN survey_round r ON r.id = m.round_id"
        " WHERE r.game_id = ? AND m.kind = 'pick'",
        (game_id,),
    )
    return {(r["round_id"], r["player"]): r["rank"] for r in rows}


def _add_rounds(conn, bank: list[Question], game, kind: str, numbers: list[int], skip: set[str] = frozenset()) -> None:
    """Copy fresh questions into the game: ones never played at this party if possible."""
    everything = {r[0].casefold() for r in conn.execute("SELECT question FROM survey_round")}
    this_game = {r[0].casefold() for r in conn.execute(
        "SELECT question FROM survey_round WHERE game_id = ?", (game["id"],))}
    fresh = [q for q in bank if q.question.casefold() not in everything | skip]
    if len(fresh) < len(numbers):
        # Every question has been played: repeats are fine, just not in the same game.
        fresh = [q for q in bank if q.question.casefold() not in this_game | skip]
    if len(fresh) < len(numbers):
        raise ActionError("Ran out of questions. Add some to the question file.", "no_questions")
    for number, q in zip(numbers, random.sample(fresh, len(numbers))):
        mult = multiplier(number, game["rounds"]) if kind == "main" else 1
        round_id = conn.execute(
            "INSERT INTO survey_round (game_id, kind, number, multiplier, question) VALUES (?, ?, ?, ?, ?)",
            (game["id"], kind, number, mult, q.question),
        ).lastrowid
        for rank, (text, points) in enumerate(q.answers.items(), start=1):
            conn.execute(
                "INSERT INTO survey_answer (round_id, rank, text, points) VALUES (?, ?, ?, ?)",
                (round_id, rank, text, points),
            )


def _can_undo(conn, game) -> bool:
    if game["status"] == "setup":
        return False
    if game["status"] != "rounds":
        return True
    rnd = _current_round(conn, game["id"])
    return rnd["number"] > 1 or bool(_moves(conn, rnd["id"]))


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
