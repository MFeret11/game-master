"""Playing Peril's board: the judge opens a clue, a team buzzes, right or wrong, back to the board."""

from __future__ import annotations

from .. import clock
from ..db import transaction
from ..party import ActionError, log_event
from .game import (DD_MIN_WAGER, buzz_seconds_left, current_game, missed, most_to_wager, open_game, phase_of,
                   team_name, teams)

WRONG_LOSES_POINTS = True                 # the TV rule: a wrong answer costs the value
BUZZ_GRACE_SECONDS = 0.5                  # a phone's buzz can take a moment to arrive
MAX_FIX = 100_000                         # a score fix bigger than this is a typo


def start(conn, party_id: int) -> None:
    game = open_game(conn, party_id, "setup")
    with transaction(conn):
        conn.execute("UPDATE peril_game SET status = 'board' WHERE id = ?", (game["id"],))
        names = [t["name"] for t in teams(conn, game["id"])]
        log_event(conn, party_id, "peril_start", "Peril: " + " vs ".join(names))


def set_picker(conn, party_id: int, team: int) -> None:
    """The judge says which team picks: who goes first, or a change."""
    game = open_game(conn, party_id, "board")
    name = team_name(conn, game["id"], team)
    with transaction(conn):
        conn.execute("UPDATE peril_game SET picker = ?, picker_since = (SELECT COALESCE(MAX(id), 0) FROM peril_score)"
                     " WHERE id = ?", (team, game["id"]))
        log_event(conn, party_id, "peril_picker", f"{name} picks")


# A clue, from opening it to the answer ------------------------------------------------


def open_clue(conn, party_id: int, clue_id: int) -> None:
    game = open_game(conn, party_id, "board")
    if game["clue_id"] is not None:
        raise ActionError("Finish the clue on screen first.", "clue_open")
    clue = conn.execute(
        "SELECT peril_clue.* FROM peril_clue JOIN peril_category c ON c.id = category_id"
        " WHERE peril_clue.id = ? AND c.game_id = ?",
        (clue_id, game["id"]),
    ).fetchone()
    if not clue:
        raise ActionError("That clue isn't on this board.", "bad_clue")
    if clue["done"]:
        raise ActionError("That clue was already played.", "clue_done")
    with transaction(conn):
        if clue["double_trouble"]:
            conn.execute(
                "UPDATE peril_game SET clue_id = ?, clue_phase = 'wager', buzzed_team = NULL,"
                " buzzers_opened_at = NULL, buzzed_at = NULL, dd_wager = NULL WHERE id = ?",
                (clue_id, game["id"]),
            )
            log_event(conn, party_id, "peril_double_trouble", "Double Trouble!")
        else:
            conn.execute(
                "UPDATE peril_game SET clue_id = ?, clue_phase = 'open', buzzed_team = NULL,"
                " buzzers_opened_at = NULL, buzzed_at = NULL, dd_wager = NULL WHERE id = ?",
                (clue_id, game["id"]),
            )
            log_event(conn, party_id, "peril_clue", f"Peril: ${clue['value']} clue")


def open_buzzers(conn, party_id: int) -> None:
    """The judge has read the clue out: it goes up, and the teams can buzz. Again later: more time to
    think. On a Double Trouble there's nobody to buzz, and its team's clock starts."""
    game = open_game(conn, party_id, "board")
    double_trouble = phase_of(game) == "reading" and game["dd_wager"] is not None
    if game["clue_phase"] != "open" and not double_trouble:
        raise ActionError("The buzzers can't open right now.", "wrong_step")
    with transaction(conn):
        if double_trouble:
            conn.execute("UPDATE peril_game SET buzzed_at = ? WHERE id = ?", (clock.now(), game["id"]))
            log_event(conn, party_id, "peril_open", "Double Trouble: the clock is running")
            return
        conn.execute("UPDATE peril_game SET buzzers_opened_at = ? WHERE id = ?", (clock.now(), game["id"]))
        log_event(conn, party_id, "peril_open", "Buzzers open")


def double_trouble_wager(conn, party_id: int, team: int, wager: int) -> None:
    """Pick the team that plays the Double Trouble and its wager. Then the judge reads the clue out."""
    game = open_game(conn, party_id, "board")
    if game["clue_phase"] != "wager":
        raise ActionError("There's no Double Trouble waiting for a wager.", "wrong_step")
    name = team_name(conn, game["id"], team)
    most = most_to_wager(conn, game["id"], team)
    if not isinstance(wager, int) or wager < DD_MIN_WAGER or wager > most:
        raise ActionError(f"{name} can wager ${DD_MIN_WAGER} to ${most:,}.", "bad_wager", most=most)
    with transaction(conn):
        conn.execute(
            "UPDATE peril_game SET clue_phase = 'buzzed', buzzed_team = ?, buzzed_at = NULL, dd_wager = ?"
            " WHERE id = ?",
            (team, wager, game["id"]),
        )
        log_event(conn, party_id, "peril_dd_wager", f"Double Trouble: {name} wagers ${wager:,}")


def buzz(conn, party_id: int, team: int, by_judge: bool = False) -> bool:
    """First team in gets it. Returns False (and changes nothing) for any later buzz.

    by_judge: the judge says who was first (a dead controller, someone shouting),
    which also works before the buzzers open and after time is up.
    """
    with transaction(conn):
        game = current_game(conn, party_id)
        if not game or game["status"] != "board" or game["clue_phase"] != "open":
            return False
        name = team_name(conn, game["id"], team)
        if team in missed(conn, game):
            return False   # they've had their one answer: the steal is for the others
        if not by_judge and (phase_of(game) == "reading"
                             or buzz_seconds_left(game, clamp=False) + BUZZ_GRACE_SECONDS <= 0):
            return False   # too early or too late
        conn.execute(
            "UPDATE peril_game SET clue_phase = 'buzzed', buzzed_team = ?, buzzed_at = ? WHERE id = ?",
            (team, clock.now(), game["id"]),
        )
        log_event(conn, party_id, "peril_buzz", f"{name} buzzed in")
    return True


def judge(conn, party_id: int, right: bool) -> None:
    """The team that buzzed is right or wrong. Wrong opens a steal for the teams that haven't missed."""
    game = open_game(conn, party_id, "board")
    if phase_of(game) != "buzzed":
        raise ActionError("Nobody has buzzed.", "wrong_step")
    team = game["buzzed_team"]
    double_trouble = game["dd_wager"] is not None
    value = conn.execute("SELECT value FROM peril_clue WHERE id = ?", (game["clue_id"],)).fetchone()["value"]
    worth = game["dd_wager"] if double_trouble else value
    delta = worth if right else (-worth if WRONG_LOSES_POINTS else 0)
    with transaction(conn):
        # Recorded even if it costs nothing: these rows are how missed knows who's had a go.
        conn.execute(
            "INSERT INTO peril_score (game_id, team, delta, clue_id) VALUES (?, ?, ?, ?)",
            (game["id"], team, delta, game["clue_id"]),
        )
        steal = not right and not double_trouble and len(missed(conn, game)) < len(teams(conn, game["id"]))
        conn.execute(
            "UPDATE peril_game SET clue_phase = ?, buzzed_team = NULL, buzzed_at = NULL, buzzers_opened_at = ?"
            " WHERE id = ?",
            ("open" if steal else "revealed", clock.now(), game["id"]),
        )
        sign = "+" if right else "−"
        log_event(conn, party_id, "peril_score", f"{team_name(conn, game['id'], team)} {sign}${abs(delta)}"
               + (": open for a steal" if steal else ""))


def reveal(conn, party_id: int) -> None:
    """Nobody knows: put the response up."""
    game = open_game(conn, party_id, "board")
    if game["clue_phase"] != "open":
        raise ActionError("Someone's answering: mark them right or wrong.", "wrong_step")
    with transaction(conn):
        conn.execute("UPDATE peril_game SET clue_phase = 'revealed' WHERE id = ?", (game["id"],))
        log_event(conn, party_id, "peril_reveal", "Peril: the answer is up")


def skip(conn, party_id: int) -> None:
    """A dud clue (it needs a picture, say): close the square for no points, before anyone has answered."""
    game = open_game(conn, party_id, "board")
    if phase_of(game) != "reading":
        raise ActionError("A clue can only be skipped before the buzzers open.", "wrong_step")
    with transaction(conn):
        finish_clue(conn, game["id"], game["clue_id"])
        log_event(conn, party_id, "peril_skip", "Skipped that clue")


def back_to_board(conn, party_id: int) -> None:
    """The room has seen the response: on to the next square."""
    game = open_game(conn, party_id, "board")
    if game["clue_phase"] != "revealed":
        raise ActionError("Finish this clue first.", "wrong_step")
    with transaction(conn):
        finish_clue(conn, game["id"], game["clue_id"])
        log_event(conn, party_id, "peril_board", "Back to the board")


def finish_clue(conn, game_id: int, clue_id: int) -> None:
    # done counts up (1, 2, 3...) in the order clues were played, so undo knows the last one.
    played = conn.execute(
        "SELECT COALESCE(MAX(q.done), 0) FROM peril_clue q JOIN peril_category c ON c.id = q.category_id"
        " WHERE c.game_id = ?", (game_id,)).fetchone()[0]
    conn.execute("UPDATE peril_clue SET done = ? WHERE id = ?", (played + 1, clue_id))
    conn.execute(
        "UPDATE peril_game SET clue_id = NULL, clue_phase = NULL, buzzed_team = NULL, dd_wager = NULL"
        " WHERE id = ?",
        (game_id,),
    )


# Any time -----------------------------------------------------------------------------


def finish(conn, party_id: int) -> None:
    """End the game with the scores as they are: no Final Peril, or no more of it."""
    game = open_game(conn, party_id, "board", "final")
    if game["clue_id"] is not None:
        raise ActionError("Finish the clue on screen first.", "clue_open")
    with transaction(conn):
        conn.execute("UPDATE peril_game SET status = 'done' WHERE id = ?", (game["id"],))
        log_event(conn, party_id, "peril_done", "Peril: final scores")


def fix_score(conn, party_id: int, team: int, amount: int) -> None:
    """The judge puts a score right by hand: amount is added (negative: taken away)."""
    game = open_game(conn, party_id, "board", "final", "done")
    name = team_name(conn, game["id"], team)
    if not isinstance(amount, int) or not amount or abs(amount) > MAX_FIX:
        raise ActionError("Pick an amount first.", "bad_amount")
    with transaction(conn):
        conn.execute("INSERT INTO peril_score (game_id, team, delta, fix) VALUES (?, ?, ?, 1)", (game["id"], team, amount))
        log_event(conn, party_id, "peril_fix", f"Score fixed: {name} {'+' if amount > 0 else '−'}${abs(amount)}")
