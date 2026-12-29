"""Setting up and playing Household Quarrel: everything the judge, or a buzzer, can do."""

from __future__ import annotations

import random

from ..db import transaction
from ..party import ActionError, log_event
from ..team_names import NAME_MAX, TEAM_COLORS, from_other_game
from .questions import Question
from .round import ROUND_CHOICES, TEAMS, Round, multiplier
from .store import (add_move, current_game, current_round, moves_of, open_game, playing, question_shown, scores, state_of,
                    team_name, teams)

DEFAULT_ROUNDS = 4
BIG_ROUND_POINTS = 90                  # a double or later round's question is worth at least this much
SUDDEN_DEATH_MULTIPLIER = 3
MAX_FIX = 1000                         # a score fix bigger than this is a typo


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
        log_event(conn, party_id, "survey_new", "Household Quarrel: a new game")
    return game_id


def set_rounds(conn, party_id: int, rounds: int) -> None:
    game = open_game(conn, party_id, "setup")
    _check_rounds(rounds)
    with transaction(conn):
        conn.execute("UPDATE survey_game SET rounds = ? WHERE id = ?", (rounds, game["id"]))
        log_event(conn, party_id, "survey_rounds", f"Household Quarrel: {rounds} rounds")


def _check_rounds(rounds) -> None:
    if rounds not in ROUND_CHOICES:
        raise ActionError(f"Pick {', '.join(map(str, ROUND_CHOICES))} rounds.", "bad_rounds")


def next_names(conn, party_id: int) -> list[str]:
    """The team names a new game would keep."""
    last = current_game(conn, party_id)
    own = [t["name"] for t in teams(conn, last["id"])] if last else list(TEAM_COLORS[:TEAMS])
    return from_other_game(conn, party_id, "survey") or own


def rename_team(conn, party_id: int, team: int, name: str) -> None:
    """Rename a team. Works any time, even mid-game."""
    game = open_game(conn, party_id)
    team_name(conn, game["id"], team)   # checks the team exists
    clean = " ".join((name or "").split())
    if not clean:
        raise ActionError("Give the team a name.", "bad_name")
    if len(clean) > NAME_MAX:
        raise ActionError(f"Keep team names to {NAME_MAX} characters.", "bad_name")
    if any(t["team"] != team and t["name"].casefold() == clean.casefold() for t in teams(conn, game["id"])):
        raise ActionError("The other team already has that name.", "bad_name")
    with transaction(conn):
        conn.execute("UPDATE survey_team SET name = ? WHERE game_id = ? AND team = ?", (clean, game["id"], team))
        log_event(conn, party_id, "survey_names", f"Household Quarrel: team {team} is now {clean}")


def start(conn, bank: list[Question], party_id: int) -> None:
    game = open_game(conn, party_id, "setup")
    with transaction(conn):
        conn.execute("UPDATE survey_game SET status = 'rounds' WHERE id = ?", (game["id"],))
        add_round(conn, bank, game, 1)
        names = [t["name"] for t in teams(conn, game["id"])]
        log_event(conn, party_id, "survey_start", "Household Quarrel: " + " vs ".join(names))


# Playing a round ----------------------------------------------------------------------


def buzz(conn, party_id: int, team: int) -> bool:
    """First team in on the face-off. Returns False (and changes nothing) for any later buzz."""
    with transaction(conn):
        game = current_game(conn, party_id)
        if not game or game["status"] != "rounds":
            return False
        name = team_name(conn, game["id"], team)
        rnd = current_round(conn, game["id"])
        state = state_of(conn, rnd)
        if state.phase != "faceoff" or state.buzzed is not None:
            return False
        add_move(conn, rnd["id"], "buzz", team=team)
        log_event(conn, party_id, "survey_buzz", f"{name} buzzed in")
    return True


def show_question(conn, party_id: int) -> None:
    """The judge has read the question out: put it on the TV. Pressing it again changes nothing."""
    game, rnd, state = playing(conn, party_id)
    if question_shown(rnd, state):
        return
    with transaction(conn):
        conn.execute("UPDATE survey_round SET question_shown = 1 WHERE id = ?", (rnd["id"],))
        log_event(conn, party_id, "survey_question", "The question is up")


def reveal(conn, party_id: int, rank: int) -> None:
    """Put an answer up. Before the round is over it scores; after, it's just shown."""
    game, rnd, state = playing(conn, party_id)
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
        add_move(conn, rnd["id"], "reveal", rank=rank)
        log_event(conn, party_id, "survey_reveal", f"#{rank}: {answer['text']}")


def reveal_rest(conn, party_id: int) -> None:
    """After the round: put up every answer nobody got, for no points."""
    game, rnd, state = playing(conn, party_id)
    if state.phase != "over":
        raise ActionError("Finish the round first.", "wrong_step")
    with transaction(conn):
        for (rank,) in conn.execute("SELECT rank FROM survey_answer WHERE round_id = ? ORDER BY rank", (rnd["id"],)):
            if rank not in state.revealed:
                add_move(conn, rnd["id"], "reveal", rank=rank)
        log_event(conn, party_id, "survey_reveal_rest", "The rest of the board")


def strike(conn, party_id: int) -> None:
    game, rnd, state = playing(conn, party_id)
    if state.phase == "over":
        raise ActionError("The round is over.", "wrong_step")
    _check_answer_turn(state)
    with transaction(conn):
        add_move(conn, rnd["id"], "strike")
        log_event(conn, party_id, "survey_strike", "Strike")


def _check_answer_turn(state: Round) -> None:
    """Answers and misses go to someone: on the face-off, a player has to have buzzed."""
    if state.phase == "faceoff" and state.answering is None:
        raise ActionError("Nobody's buzzed yet: who was first?", "no_buzz")
    if state.phase == "choose":
        raise ActionError("The face-off is won: play or pass first.", "wrong_step")


def take_control(conn, party_id: int, team: int) -> None:
    """The face-off winner's call: this team plays the board (the winner, or the other team on a pass)."""
    game, rnd, state = playing(conn, party_id)
    name = team_name(conn, game["id"], team)
    if state.phase == "faceoff":
        raise ActionError("Finish the face-off first.", "wrong_step")
    if state.phase != "choose":
        raise ActionError("A team is already playing this one.", "wrong_step")
    winner = team_name(conn, game["id"], state.faceoff_winner)
    said = f"{name} plays" if team == state.faceoff_winner else f"{winner} passes to {name}"
    with transaction(conn):
        add_move(conn, rnd["id"], "control", team=team)
        log_event(conn, party_id, "survey_control", said)


def swap_question(conn, bank: list[Question], party_id: int) -> None:
    """A dud question: swap it for another, before anyone has answered."""
    game, rnd, state = playing(conn, party_id)
    if moves_of(conn, rnd["id"]):
        raise ActionError("Swap a question before anyone answers it.", "wrong_step")
    with transaction(conn):
        old = rnd["question"]
        conn.execute("DELETE FROM survey_round WHERE id = ?", (rnd["id"],))
        add_round(conn, bank, game, rnd["number"], sudden_death=bool(rnd["sudden_death"]), skip={old.casefold()})
        log_event(conn, party_id, "survey_swap", "New question")


# From round to round ------------------------------------------------------------------


def next_round(conn, bank: list[Question], party_id: int) -> None:
    """On to the next question, or the final scores after the last one (sudden death on a tie)."""
    game, rnd, state = playing(conn, party_id)
    if state.phase != "over":
        raise ActionError("Finish this round first.", "wrong_step")
    with transaction(conn):
        if rnd["number"] >= game["rounds"] or rnd["sudden_death"]:
            _end_game(conn, bank, game, party_id, rnd)
        else:
            add_round(conn, bank, game, rnd["number"] + 1)
            log_event(conn, party_id, "survey_round", f"Household Quarrel: round {rnd['number'] + 1}")


def finish_early(conn, bank: list[Question], party_id: int) -> None:
    """Parties run late: final scores now, after a finished round (sudden death on a tie)."""
    game, rnd, state = playing(conn, party_id)
    if state.phase != "over":
        raise ActionError("Finish this round first.", "wrong_step")
    with transaction(conn):
        # The number of rounds stays as set: the next game starts with it again.
        _end_game(conn, bank, game, party_id, rnd)


def _end_game(conn, bank: list[Question], game, party_id: int, rnd) -> None:
    """Final scores, or a sudden-death round if the top teams are tied."""
    totals = scores(conn, game["id"])
    if list(totals.values()).count(max(totals.values())) > 1:
        add_round(conn, bank, game, rnd["number"] + 1, sudden_death=True)
        log_event(conn, party_id, "survey_sudden_death", "Household Quarrel: it's a tie! Sudden death")
        return
    conn.execute("UPDATE survey_game SET status = 'done' WHERE id = ?", (game["id"],))
    log_event(conn, party_id, "survey_done", "Household Quarrel: final scores")


def add_round(conn, bank: list[Question], game, number: int, sudden_death: bool = False,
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


# Any time -----------------------------------------------------------------------------


def fix_score(conn, party_id: int, team: int, amount: int) -> None:
    """The judge puts a score right by hand: amount is added (negative: taken away)."""
    game = open_game(conn, party_id, "rounds", "done")
    name = team_name(conn, game["id"], team)
    if not isinstance(amount, int) or not amount or abs(amount) > MAX_FIX:
        raise ActionError("Pick an amount first.", "bad_amount")
    with transaction(conn):
        conn.execute("INSERT INTO survey_fix (game_id, team, delta) VALUES (?, ?, ?)", (game["id"], team, amount))
        log_event(conn, party_id, "survey_fix", f"Score fixed: {name} {amount:+}")
