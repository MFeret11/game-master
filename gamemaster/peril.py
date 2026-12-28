"""Peril: two or more teams, one board, buzzers (SPEC §6).

The night's other games run by hand this year, so this works on its own: no
players needed, just teams named at the start. A team's number (1 to 6) is its color,
and every buzz and score refers to it; numbers can have gaps (Blue and Green are 1 and 3).

The judge runs all of it from a phone (/judge): a person who hosts and doesn't
play. The TV only shows the game, and the teams' controllers (or phones) buzz.

How a clue goes (the phases the screens see):
    reading   the clue is on the TV and the judge reads it out; no buzzing yet
    open      the judge opened the buzzers: they're live for BUZZ_SECONDS
    buzzed    one team rang in first and gives ONE answer out loud, with
              ANSWER_SECONDS on the clock (shown only: the judge decides).
              Right: the value, and the response goes up. Wrong: they lose it,
              and it's back to "open" for the teams that haven't missed (a
              steal). Once every team has missed, the response goes up.
    revealed  the response is on the TV; the judge goes back to the board

A Double Trouble starts at "wager" instead: the clue stays hidden while the judge
picks the team that plays it and enters their wager. Then it goes straight to
"buzzed" for that team (no buzzers, no steal), and right or wrong is worth the wager.

undo() always steps back exactly one thing the judge did (see _undo_step).

Every action is one transaction that bumps the party version (via party._event),
so every screen redraws and a restart loses nothing.
"""

from __future__ import annotations

import random
import sqlite3
import time

from .clues import EASY, is_easy, shuffled
from .db import transaction
from .party import ActionError, _event
from .team_names import TEAM_COLORS, from_other_game

MIN_TEAMS = 2
MAX_TEAMS = 6                             # six colors, six laptop keys (1-6)
# 5 categories of 4 clues: 20 is a good length for a party (the show's 30 dragged on the
# test night). Every real category has 5 clues; the last, hardest one is left out.
COLUMNS = 5
ROW_VALUES = (200, 400, 600, 800)         # what the board shows, whatever it was on air
WRONG_LOSES_POINTS = True                 # the TV rule: a wrong answer costs the value
NAME_MAX = 16                             # fits a score box on the TV
FINAL_SECONDS = 30                        # think music length
READING_WORDS_PER_SECOND = 2              # a Double Trouble's answer clock allows for reading it out
BUZZ_SECONDS = 15                         # once the judge opens the buzzers (the show gives about 5; friends asked for more)
ANSWER_SECONDS = 16                       # after a buzz (the show gives about 5; friends asked for more)
BUZZ_GRACE_SECONDS = 0.5                  # a phone's buzz can take a moment to arrive

DOUBLE_TROUBLES = 2                         # per board, in different columns
DD_ROW_WEIGHTS = (0, 1, 3, 3)             # how likely each row ($200 ... $800) is to hide one
DD_ALWAYS_ALLOWED = 1000                  # a team with less than this can still wager this much
DD_MIN_WAGER = 5
MAX_FIX = 100_000                         # a score fix bigger than this is a typo

now = time.time                           # swapped out in tests

# Where each difficulty gets its columns: the hand-picked easy list (clues.EASY_FILE), or
# the show's first ("single") and second ("double") rounds, which are hard for a party.
DIFFICULTY_LEVELS = {
    "easier": [EASY] * COLUMNS,
    "mixed": [EASY] * 3 + ["single"] * 2,
    "harder": ["single"] * 3 + ["double"] * 2,
}
DEFAULT_DIFFICULTY = "easier"


# Making a board ---------------------------------------------------------------


def new_game(conn, clues, party_id: int, difficulty: str = DEFAULT_DIFFICULTY, fresh_names: bool = False) -> int:
    """Start a fresh game in setup, with a random board. Keeps the last game's teams
    (or Household Quarrel's names, if they're newer: see team_names.py).

    fresh_names: as many teams, but back to their colors' names.
    """
    _check_difficulty(difficulty)
    last = current_game(conn, party_id)
    numbers = [t["team"] for t in teams(conn, last["id"])] if last else list(range(1, MIN_TEAMS + 1))
    names = [_default_name(n) for n in numbers] if fresh_names else next_names(conn, party_id)
    with transaction(conn):
        game_id = conn.execute(
            "INSERT INTO peril_game (party_id, difficulty) VALUES (?, ?)", (party_id, difficulty)
        ).lastrowid
        for number, name in zip(numbers, names):
            _insert_team(conn, game_id, number, name)
        levels = DIFFICULTY_LEVELS[difficulty][:]
        random.shuffle(levels)   # so the harder columns aren't always on the right
        for col, level in enumerate(levels):
            _fill_column(conn, clues, game_id, col, level)
        if last and not last["double_troubles"]:     # played without them last time: the same again
            conn.execute("UPDATE peril_game SET double_troubles = 0 WHERE id = ?", (game_id,))
        else:
            _hide_double_troubles(conn, game_id)
        _event(conn, party_id, None, "peril_new", "Peril! A new board is ready")
    return game_id


def next_names(conn, party_id: int) -> list[str]:
    """The team names a new game would keep."""
    last = current_game(conn, party_id)
    own = [t["name"] for t in teams(conn, last["id"])] if last else [_default_name(n) for n in range(1, MIN_TEAMS + 1)]
    return from_other_game(conn, party_id, "peril") or own


def reroll(conn, clues, party_id: int, col: int) -> None:
    """Swap one category for another of the same difficulty (setup only)."""
    game = _game(conn, party_id, "setup")
    category = conn.execute(
        "SELECT * FROM peril_category WHERE game_id = ? AND col = ?", (game["id"], col)
    ).fetchone()
    if not category:
        raise ActionError("There's no such column.", "bad_column")
    # A Double Trouble hidden in this column stays in the same square.
    dd_rows = [r["row"] for r in conn.execute(
        "SELECT row FROM peril_clue WHERE category_id = ? AND double_trouble = 1", (category["id"],))]
    with transaction(conn):
        # skip: deleting the old category frees its key, and we don't want it straight back.
        conn.execute("DELETE FROM peril_category WHERE id = ?", (category["id"],))
        level = EASY if is_easy(clues, category["source_key"]) else category["level"]
        new_id = _fill_column(conn, clues, game["id"], col, level, skip=category["source_key"])
        for row in dd_rows:
            conn.execute(
                "UPDATE peril_clue SET double_trouble = 1 WHERE category_id = ? AND row = ?", (new_id, row)
            )
        _event(conn, party_id, None, "peril_reroll", f"New category: column {col + 1}")


def set_difficulty(conn, clues, party_id: int, difficulty: str) -> None:
    """Change difficulty before the board starts. Makes a new board, keeping the teams."""
    game = _game(conn, party_id, "setup")
    _check_difficulty(difficulty)
    if difficulty != game["difficulty"]:
        new_game(conn, clues, party_id, difficulty)


def set_double_troubles(conn, party_id: int, on: bool) -> None:
    """Play with or without Double Troubles (setup only)."""
    game = _game(conn, party_id, "setup")
    with transaction(conn):
        conn.execute("UPDATE peril_game SET double_troubles = ? WHERE id = ?", (int(on), game["id"]))
        conn.execute("UPDATE peril_clue SET double_trouble = 0 WHERE category_id IN"
                     " (SELECT id FROM peril_category WHERE game_id = ?)", (game["id"],))
        if on:
            _hide_double_troubles(conn, game["id"])
        _event(conn, party_id, None, "peril_double_troubles", f"Double Troubles {'on' if on else 'off'}")


# Teams ----------------------------------------------------------------------------


def add_team(conn, party_id: int, name: str | None = None) -> None:
    """Add a team (setup only), in the first color nobody has. With no name it's called by its color."""
    game = _game(conn, party_id, "setup")
    taken = {t["team"] for t in teams(conn, game["id"])}
    if len(taken) >= MAX_TEAMS:
        raise ActionError(f"{MAX_TEAMS} teams at most.", "too_many_teams")
    number = next(n for n in range(1, MAX_TEAMS + 1) if n not in taken)
    name = _clean_team_name(conn, game["id"], name) if name else _free_default_name(conn, game["id"], number)
    with transaction(conn):
        _insert_team(conn, game["id"], number, name)
        _event(conn, party_id, None, "peril_team_add", f"Peril: {name} joined")


def _insert_team(conn, game_id: int, number: int, name: str) -> None:
    conn.execute("INSERT INTO peril_team (game_id, team, name) VALUES (?, ?, ?)", (game_id, number, name))


def remove_team(conn, party_id: int, team: int) -> None:
    """Remove a team (setup only, so nobody has points yet). The others keep their numbers,
    which are their colors and what their controllers are set to."""
    game = _game(conn, party_id, "setup")
    name = _team_name(conn, game["id"], team)
    if len(teams(conn, game["id"])) <= MIN_TEAMS:
        raise ActionError(f"Peril needs at least {MIN_TEAMS} teams.", "too_few_teams")
    with transaction(conn):
        conn.execute("DELETE FROM peril_team WHERE game_id = ? AND team = ?", (game["id"], team))
        _event(conn, party_id, None, "peril_team_remove", f"Peril: {name} left")


def pick_teams(conn, party_id: int, picked: list[int], drop_empty: bool = False) -> None:
    """The teams the controllers picked are in the game (setup only).

    drop_empty: a team nobody picked goes, if it only ever had its color's name. So Blue
    and Green play without an empty Red between them.
    """
    game = _game(conn, party_id, "setup")
    picked = sorted({n for n in picked if 1 <= n <= MAX_TEAMS})
    before = [t["team"] for t in teams(conn, game["id"])]
    with transaction(conn):
        for number in picked:
            if number not in before:
                _insert_team(conn, game["id"], number, _free_default_name(conn, game["id"], number))
        if drop_empty and len(picked) >= MIN_TEAMS:
            for t in teams(conn, game["id"]):
                if t["team"] not in picked and t["name"] == _default_name(t["team"]):
                    conn.execute("DELETE FROM peril_team WHERE game_id = ? AND team = ?", (game["id"], t["team"]))
        after = [t["team"] for t in teams(conn, game["id"])]
        if after != before:
            _event(conn, party_id, None, "peril_team_add",
                   "Peril: " + ", ".join(t["name"] for t in teams(conn, game["id"])) + " are in")


def rename_team(conn, party_id: int, team: int, name: str) -> None:
    """Rename a team. Works any time, even mid-game."""
    game = _game(conn, party_id)
    _team_name(conn, game["id"], team)   # checks the team exists
    clean = _clean_team_name(conn, game["id"], name, team)
    with transaction(conn):
        conn.execute(
            "UPDATE peril_team SET name = ? WHERE game_id = ? AND team = ?", (clean, game["id"], team)
        )
        _event(conn, party_id, None, "peril_names", f"Peril: team {team} is now {clean}")


def start(conn, party_id: int) -> None:
    game = _game(conn, party_id, "setup")
    with transaction(conn):
        conn.execute("UPDATE peril_game SET status = 'board' WHERE id = ?", (game["id"],))
        names = [t["name"] for t in teams(conn, game["id"])]
        _event(conn, party_id, None, "peril_start", "Peril: " + " vs ".join(names))


# Playing a clue ---------------------------------------------------------------


def set_picker(conn, party_id: int, team: int) -> None:
    """The judge says which team picks: who goes first, or a change."""
    game = _game(conn, party_id, "board")
    name = _team_name(conn, game["id"], team)
    with transaction(conn):
        conn.execute("UPDATE peril_game SET picker = ?, picker_since = (SELECT COALESCE(MAX(id), 0) FROM peril_score)"
                     " WHERE id = ?", (team, game["id"]))
        _event(conn, party_id, None, "peril_picker", f"{name} picks")


def open_clue(conn, party_id: int, clue_id: int) -> None:
    game = _game(conn, party_id, "board")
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
            _event(conn, party_id, None, "peril_double_trouble", "Double Trouble!")
        else:
            conn.execute(
                "UPDATE peril_game SET clue_id = ?, clue_phase = 'open', buzzed_team = NULL,"
                " buzzers_opened_at = NULL, buzzed_at = NULL, dd_wager = NULL WHERE id = ?",
                (clue_id, game["id"]),
            )
            _event(conn, party_id, None, "peril_clue", f"Peril: ${clue['value']} clue")


def open_buzzers(conn, party_id: int) -> None:
    """The judge has read the clue out: the teams can buzz. Again later: more time to think."""
    game = _game(conn, party_id, "board")
    if game["clue_phase"] != "open":
        raise ActionError("The buzzers can't open right now.", "wrong_step")
    with transaction(conn):
        conn.execute("UPDATE peril_game SET buzzers_opened_at = ? WHERE id = ?", (now(), game["id"]))
        _event(conn, party_id, None, "peril_open", "Buzzers open")


def double_trouble_wager(conn, party_id: int, team: int, wager: int) -> None:
    """Pick the team that plays the Double Trouble and its wager. Then the clue shows."""
    game = _game(conn, party_id, "board")
    if game["clue_phase"] != "wager":
        raise ActionError("There's no Double Trouble waiting for a wager.", "wrong_step")
    name = _team_name(conn, game["id"], team)
    most = _dd_max_wager(conn, game["id"], team)
    if not isinstance(wager, int) or wager < DD_MIN_WAGER or wager > most:
        raise ActionError(f"{name} can wager ${DD_MIN_WAGER} to ${most:,}.", "bad_wager", most=most)
    with transaction(conn):
        conn.execute(
            "UPDATE peril_game SET clue_phase = 'buzzed', buzzed_team = ?, buzzed_at = ?, dd_wager = ?"
            " WHERE id = ?",
            (team, now(), wager, game["id"]),
        )
        _event(conn, party_id, None, "peril_dd_wager", f"Double Trouble: {name} wagers ${wager:,}")


def buzz(conn, party_id: int, team: int, by_judge: bool = False) -> bool:
    """First team in gets it. Returns False (and changes nothing) for any later buzz.

    by_judge: the judge says who was first (a dead controller, someone shouting),
    which also works before the buzzers open and after time is up.
    """
    with transaction(conn):
        game = current_game(conn, party_id)
        if not game or game["status"] != "board" or game["clue_phase"] != "open":
            return False
        name = _team_name(conn, game["id"], team)
        if team in _missed(conn, game):
            return False   # they've had their one answer: the steal is for the others
        if not by_judge and (_phase(game) == "reading"
                             or _buzz_seconds_left(game, clamp=False) + BUZZ_GRACE_SECONDS <= 0):
            return False   # too early or too late
        conn.execute(
            "UPDATE peril_game SET clue_phase = 'buzzed', buzzed_team = ?, buzzed_at = ? WHERE id = ?",
            (team, now(), game["id"]),
        )
        _event(conn, party_id, None, "peril_buzz", f"{name} buzzed in")
    return True


def judge(conn, party_id: int, right: bool) -> None:
    """The team that buzzed is right or wrong. Wrong opens a steal for the teams that haven't missed."""
    game = _game(conn, party_id, "board")
    if game["clue_phase"] != "buzzed":
        raise ActionError("Nobody has buzzed.", "wrong_step")
    team = game["buzzed_team"]
    double_trouble = game["dd_wager"] is not None
    value = conn.execute("SELECT value FROM peril_clue WHERE id = ?", (game["clue_id"],)).fetchone()["value"]
    worth = game["dd_wager"] if double_trouble else value
    delta = worth if right else (-worth if WRONG_LOSES_POINTS else 0)
    with transaction(conn):
        # Recorded even if it costs nothing: these rows are how _missed knows who's had a go.
        conn.execute(
            "INSERT INTO peril_score (game_id, team, delta, clue_id) VALUES (?, ?, ?, ?)",
            (game["id"], team, delta, game["clue_id"]),
        )
        steal = not right and not double_trouble and len(_missed(conn, game)) < len(teams(conn, game["id"]))
        conn.execute(
            "UPDATE peril_game SET clue_phase = ?, buzzed_team = NULL, buzzed_at = NULL, buzzers_opened_at = ?"
            " WHERE id = ?",
            ("open" if steal else "revealed", now(), game["id"]),
        )
        sign = "+" if right else "−"
        _event(conn, party_id, None, "peril_score", f"{_team_name(conn, game['id'], team)} {sign}${abs(delta)}"
               + (": open for a steal" if steal else ""))


def reveal(conn, party_id: int) -> None:
    """Nobody knows: put the response up."""
    game = _game(conn, party_id, "board")
    if game["clue_phase"] != "open":
        raise ActionError("Someone's answering: mark them right or wrong.", "wrong_step")
    with transaction(conn):
        conn.execute("UPDATE peril_game SET clue_phase = 'revealed' WHERE id = ?", (game["id"],))
        _event(conn, party_id, None, "peril_reveal", "Peril: the answer is up")


def skip(conn, party_id: int) -> None:
    """A dud clue (it needs a picture, say): close the square for no points, before anyone has answered."""
    game = _game(conn, party_id, "board")
    double_trouble = game["clue_phase"] == "buzzed" and game["dd_wager"] is not None
    if _phase(game) != "reading" and not double_trouble:
        raise ActionError("A clue can only be skipped before the buzzers open.", "wrong_step")
    with transaction(conn):
        _finish_clue(conn, game["id"], game["clue_id"])
        _event(conn, party_id, None, "peril_skip", "Skipped that clue")


def back_to_board(conn, party_id: int) -> None:
    """The room has seen the response: on to the next square."""
    game = _game(conn, party_id, "board")
    if game["clue_phase"] != "revealed":
        raise ActionError("Finish this clue first.", "wrong_step")
    with transaction(conn):
        _finish_clue(conn, game["id"], game["clue_id"])
        _event(conn, party_id, None, "peril_board", "Back to the board")


def finish(conn, party_id: int) -> None:
    """End the game with the scores as they are: no Final Peril, or no more of it."""
    game = _game(conn, party_id, "board", "final")
    if game["clue_id"] is not None:
        raise ActionError("Finish the clue on screen first.", "clue_open")
    with transaction(conn):
        conn.execute("UPDATE peril_game SET status = 'done' WHERE id = ?", (game["id"],))
        _event(conn, party_id, None, "peril_done", "Peril: final scores")


def undo(conn, party_id: int) -> None:
    """Step back exactly one thing the judge did."""
    game = _game(conn, party_id)
    if game["status"] == "setup" and _game_before(conn, game):
        with transaction(conn):       # a new game started by mistake: the last one comes back as it was
            conn.execute("DELETE FROM peril_game WHERE id = ?", (game["id"],))
            _event(conn, party_id, None, "peril_undo", f"Undo: {UNDO_NEW_GAME}")
        return
    step = _undo_step(conn, game)
    if not step:
        raise ActionError("Nothing to undo.", "nothing_to_undo")
    label, changes, score = step
    with transaction(conn):
        if score is not None:
            conn.execute("UPDATE peril_score SET undone = 1 WHERE id = ?", (score,))
        if "clue_id" in changes and changes["clue_id"] is not None:
            conn.execute("UPDATE peril_clue SET done = 0 WHERE id = ?", (changes["clue_id"],))
        columns = ", ".join(f"{column} = ?" for column in changes)   # names from _undo_step, never from a request
        conn.execute(f"UPDATE peril_game SET {columns} WHERE id = ?", (*changes.values(), game["id"]))
        _event(conn, party_id, None, "peril_undo", f"Undo: {label}")


UNDO_NEW_GAME = "back to the game before"


def _game_before(conn, game) -> bool:
    return conn.execute("SELECT 1 FROM peril_game WHERE party_id = ? AND id < ?",
                        (game["party_id"], game["id"])).fetchone() is not None


def fix_score(conn, party_id: int, team: int, amount: int) -> None:
    """The judge puts a score right by hand: amount is added (negative: taken away)."""
    game = _game(conn, party_id, "board", "final", "done")
    name = _team_name(conn, game["id"], team)
    if not isinstance(amount, int) or not amount or abs(amount) > MAX_FIX:
        raise ActionError("Pick an amount first.", "bad_amount")
    with transaction(conn):
        conn.execute("INSERT INTO peril_score (game_id, team, delta, fix) VALUES (?, ?, ?, 1)", (game["id"], team, amount))
        _event(conn, party_id, None, "peril_fix", f"Score fixed: {name} {'+' if amount > 0 else '−'}${abs(amount)}")


def _undo_step(conn, game) -> tuple[str, dict, int | None] | None:
    """What undo would do now: (words for the judge's button, peril_game columns to set, the score to take back)."""
    def last_score(clue_id):
        return conn.execute(
            "SELECT * FROM peril_score WHERE game_id = ? AND clue_id IS ? AND undone = 0 AND fix = 0 ORDER BY id DESC LIMIT 1",
            (game["id"], clue_id)).fetchone()

    def answering_again(score):
        verdict = "right" if score["delta"] > 0 else "wrong"
        return (f"{_team_name(conn, game['id'], score['team'])} wasn't {verdict}",
                {"clue_phase": "buzzed", "buzzed_team": score["team"], "buzzed_at": now()}, score["id"])

    if game["status"] == "board" and game["clue_id"] is not None:
        phase = _phase(game)
        if phase == "buzzed":
            if game["dd_wager"] is not None:
                return ("change the team or wager",
                        {"clue_phase": "wager", "buzzed_team": None, "buzzed_at": None, "dd_wager": None}, None)
            reopened = None if game["buzzers_opened_at"] is None else now()
            return ("cancel the buzz", {"clue_phase": "open", "buzzed_team": None, "buzzed_at": None,
                                        "buzzers_opened_at": reopened}, None)
        score = last_score(game["clue_id"])
        # A miss with teams still able to steal, and the response up anyway: the judge
        # revealed it. That's the step to take back first.
        gave_up = (phase == "revealed" and score and score["delta"] <= 0 and game["dd_wager"] is None
                   and len(_missed(conn, game)) < len(teams(conn, game["id"])))
        if score and not gave_up:
            return answering_again(score)
        if phase == "revealed":
            return "hide the answer", {"clue_phase": "open", "buzzers_opened_at": now()}, None
        if phase == "open":
            return "close the buzzers", {"buzzers_opened_at": None}, None
        return "wrong square", {"clue_id": None, "clue_phase": None}, None       # reading, or a wager
    if game["status"] == "board":
        last = conn.execute(
            "SELECT q.id, q.double_trouble FROM peril_clue q JOIN peril_category c ON c.id = q.category_id"
            " WHERE c.game_id = ? AND q.done > 0 ORDER BY q.done DESC, q.id DESC LIMIT 1", (game["id"],)).fetchone()
        if not last:
            return "back to setup", {"status": "setup"}, None
        score = last_score(last["id"])
        if last["double_trouble"] and not score:      # it was skipped: back to its wager
            return "bring back the skipped clue", {"clue_id": last["id"], "clue_phase": "wager"}, None
        wager = abs(score["delta"]) if last["double_trouble"] else None
        return ("back to the last clue", {"clue_id": last["id"], "clue_phase": "revealed", "dd_wager": wager,
                                          "buzzers_opened_at": now()}, None)
    if game["status"] == "done" and not all(_final_scored(conn, game["id"], t["team"]) for t in teams(conn, game["id"])):
        return "keep playing", {"status": "final" if game["final_phase"] else "board"}, None      # see finish
    if game["status"] in ("final", "done"):
        score = last_score(None)
        if score:
            return (f"{_team_name(conn, game['id'], score['team'])}'s wager",
                    {"status": "final", "final_phase": "revealed"}, score["id"])
        if game["final_phase"] == "revealed":
            return "hide the answer", {"final_phase": "clue"}, None
        if game["final_phase"] == "clue":
            return "hide the clue", {"final_phase": "category", "final_clue_at": None}, None
        return "back to the board", {"status": "board", "final_phase": None}, None
    return None


# Final Peril -----------------------------------------------------------------


def start_final(conn, clues, party_id: int) -> None:
    """Show the Final Peril category. Allowed any time on the board (parties run late)."""
    game = _game(conn, party_id, "board")
    if game["clue_id"] is not None:
        raise ActionError("Finish the clue on screen first.", "clue_open")
    used = {r[0] for r in conn.execute("SELECT final_key FROM peril_game WHERE final_key IS NOT NULL")}
    final = next((r for r in shuffled(clues, "final", EASY if game["difficulty"] == "easier" else None) if r["key"] not in used), None)
    if not final:
        raise ActionError("Couldn't find a Final Peril clue.", "no_final")
    with transaction(conn):
        conn.execute(
            "UPDATE peril_game SET status = 'final', final_phase = 'category', final_key = ?,"
            " final_category = ?, final_text = ?, final_response = ? WHERE id = ?",
            (final["key"], final["category"], final["text"], final["response"], game["id"]),
        )
        _event(conn, party_id, None, "peril_final", "Final Peril! Write down your wagers")


def show_final_clue(conn, party_id: int) -> None:
    game = _game(conn, party_id, "final")
    if game["final_phase"] != "category":
        raise ActionError("The clue is already up.", "wrong_step")
    with transaction(conn):
        conn.execute(
            "UPDATE peril_game SET final_phase = 'clue', final_clue_at = datetime('now') WHERE id = ?",
            (game["id"],),
        )
        _event(conn, party_id, None, "peril_final_clue", "Final Peril: write your answers")


def reveal_final(conn, party_id: int) -> None:
    game = _game(conn, party_id, "final")
    if game["final_phase"] != "clue":
        raise ActionError("Show the clue first.", "wrong_step")
    with transaction(conn):
        conn.execute("UPDATE peril_game SET final_phase = 'revealed' WHERE id = ?", (game["id"],))
        _event(conn, party_id, None, "peril_final_reveal", "Final Peril: the answer is up")


def score_final(conn, party_id: int, team: int, wager: int, right: bool) -> None:
    """Enter one team's written wager and whether their written answer was right."""
    game = _game(conn, party_id, "final")
    name = _team_name(conn, game["id"], team)
    if game["final_phase"] != "revealed":
        raise ActionError("Reveal the answer first.", "wrong_step")
    if _final_scored(conn, game["id"], team):
        raise ActionError("That team is already scored. Undo to change it.", "already_scored")
    most = max(scores(conn, game["id"])[team], 0)
    if not isinstance(wager, int) or wager < 0 or wager > most:
        raise ActionError(f"{name} can wager $0 to ${most}.", "bad_wager", most=most)
    delta = wager if right else -wager
    with transaction(conn):
        conn.execute(
            "INSERT INTO peril_score (game_id, team, delta) VALUES (?, ?, ?)", (game["id"], team, delta)
        )
        if all(_final_scored(conn, game["id"], t["team"]) for t in teams(conn, game["id"])):
            conn.execute("UPDATE peril_game SET status = 'done' WHERE id = ?", (game["id"],))
        sign = "+" if delta >= 0 else "−"
        _event(conn, party_id, None, "peril_final_score", f"Final Peril: {name} {sign}${abs(delta)}")


# Reading state ------------------------------------------------------------------


def current_game(conn, party_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM peril_game WHERE party_id = ? ORDER BY id DESC LIMIT 1", (party_id,)
    ).fetchone()


def teams(conn, game_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT team, name FROM peril_team WHERE game_id = ? ORDER BY team", (game_id,)
    ).fetchall()


def scores(conn, game_id: int) -> dict[int, int]:
    """Each team's score, by team number."""
    totals = {t["team"]: 0 for t in teams(conn, game_id)}
    for row in conn.execute(
        "SELECT team, SUM(delta) AS total FROM peril_score WHERE game_id = ? AND undone = 0 GROUP BY team",
        (game_id,),
    ):
        totals[row["team"]] = row["total"]
    return totals


def view(conn, party_id: int) -> dict | None:
    """What the screens draw. Responses are only included once revealed."""
    game = current_game(conn, party_id)
    if not game:
        return None
    totals = scores(conn, game["id"])
    categories = []
    for cat in conn.execute(
        "SELECT * FROM peril_category WHERE game_id = ? ORDER BY col", (game["id"],)
    ):
        # won_by: the team whose score went up on this clue (the latest change not
        # undone), so the board can mark a played clue in the winner's color.
        clues = conn.execute(
            "SELECT id, row, value, done,"
            " (SELECT team FROM peril_score s WHERE s.clue_id = peril_clue.id AND s.undone = 0 AND s.delta > 0"
            "  ORDER BY s.id DESC LIMIT 1) AS won_by"
            " FROM peril_clue WHERE category_id = ? ORDER BY row", (cat["id"],)
        ).fetchall()
        categories.append({
            "col": cat["col"], "name": cat["name"], "note": cat["note"],
            "clues": [{"id": c["id"], "value": c["value"], "done": bool(c["done"]), "won_by": c["won_by"]}
                      for c in clues],
        })
    clue = None
    if game["clue_id"] is not None:
        row = conn.execute(
            "SELECT peril_clue.*, c.name AS category, c.note FROM peril_clue"
            " JOIN peril_category c ON c.id = category_id WHERE peril_clue.id = ?",
            (game["clue_id"],),
        ).fetchone()
        phase = _phase(game)
        double_trouble = bool(row["double_trouble"])
        answer_seconds = ANSWER_SECONDS + (_reading_seconds(conn, row["id"]) if double_trouble else 0)
        clue = {
            "id": row["id"], "category": row["category"], "note": row["note"], "value": row["value"],
            # Hidden while a Double Trouble's wager is being chosen, like on the show.
            "text": row["text"] if phase != "wager" else None,
            "phase": phase, "buzzed": game["buzzed_team"],
            "missed": _missed(conn, game),     # teams that already answered wrong: the others can steal
            "winner": _winner(conn, game),     # the team that got it right
            "double_trouble": double_trouble,
            "wager": game["dd_wager"],
            # Wager limits for each team, and the team that picked the square: it plays alone.
            "wager_limits": [
                {"team": t["team"], "min": DD_MIN_WAGER, "max": _dd_max_wager(conn, game["id"], t["team"])}
                for t in teams(conn, game["id"])
            ] if phase == "wager" else None,
            "suggested_team": _next_team(conn, game) if phase == "wager" else None,
            "response": row["response"] if game["clue_phase"] == "revealed" else None,
            # Timers, counted on the server so every screen agrees. Screens count down locally.
            "buzz_seconds": BUZZ_SECONDS,
            "buzz_left": _buzz_seconds_left(game) if phase == "open" else None,
            "answer_seconds": answer_seconds,
            "answer_left": max(answer_seconds - (now() - game["buzzed_at"]), 0)
            if game["clue_phase"] == "buzzed" and game["buzzed_at"] else None,
        }
    final = None
    if game["final_phase"]:
        phase = game["final_phase"]
        final = {
            "phase": phase,
            "category": game["final_category"],
            "text": game["final_text"] if phase in ("clue", "revealed") else None,
            "response": game["final_response"] if phase == "revealed" else None,
            "seconds": FINAL_SECONDS,
            # Counted on the server, so a refreshed TV shows the same countdown.
            "seconds_left": _seconds_left(conn, game["final_clue_at"]) if phase == "clue" else None,
            "scored": [t for t in totals if _final_scored(conn, game["id"], t)],   # team numbers
        }
    left_to_play = conn.execute(
        "SELECT COUNT(*) FROM peril_clue JOIN peril_category c ON c.id = category_id"
        " WHERE c.game_id = ? AND done = 0",
        (game["id"],),
    ).fetchone()[0]
    step = _undo_step(conn, game)
    return {
        "id": game["id"],
        "status": game["status"],
        "difficulty": game["difficulty"],
        "double_troubles": bool(game["double_troubles"]),
        "next_names": next_names(conn, party_id),
        "teams": [
            {"team": t["team"], "name": t["name"], "score": totals[t["team"]],
             "max_wager": max(totals[t["team"]], 0)}
            for t in teams(conn, game["id"])
        ],
        "min_teams": MIN_TEAMS,
        "max_teams": MAX_TEAMS,
        # Once the game is over: the top team, or every team tied for the top.
        "winners": [t for t, score in totals.items() if score == max(totals.values())]
        if game["status"] == "done" else [],
        "categories": categories,
        "clue": clue,
        "final": final,
        "clues_left": left_to_play,
        # A new game can be taken back too, until it starts.
        "undo": step[0] if step else UNDO_NEW_GAME if game["status"] == "setup" and _game_before(conn, game) else None,  # what the judge's Undo would do, in words
        "next_team": _next_team(conn, game),   # picks the next square
    }


def card(conn, party_id: int) -> dict | None:
    """For the judge only: the response, before anyone else sees it.

    A Double Trouble's clue stays off it until the wager is in, like on the TV.
    """
    game = current_game(conn, party_id)
    if not game:
        return None
    if game["status"] == "final":
        return {"id": "final", "text": game["final_text"], "response": game["final_response"]}
    if game["clue_id"] is None or game["clue_phase"] == "wager":
        return None
    return dict(conn.execute("SELECT id, text, response FROM peril_clue WHERE id = ?", (game["clue_id"],)).fetchone())


# Internals ----------------------------------------------------------------------


def _phase(game: sqlite3.Row) -> str | None:
    """The clue's phase. "reading" is stored as open buzzers that haven't been opened yet."""
    if game["clue_phase"] == "open" and game["buzzers_opened_at"] is None:
        return "reading"
    return game["clue_phase"]


def _missed(conn, game: sqlite3.Row) -> list[int]:
    """The teams that already answered the clue on screen wrong."""
    return [r["team"] for r in conn.execute(
        "SELECT team FROM peril_score WHERE game_id = ? AND clue_id = ? AND undone = 0 AND delta <= 0 ORDER BY id",
        (game["id"], game["clue_id"]))]


def _winner(conn, game: sqlite3.Row) -> int | None:
    row = conn.execute(
        "SELECT team FROM peril_score WHERE game_id = ? AND clue_id = ? AND undone = 0 AND delta > 0",
        (game["id"], game["clue_id"])).fetchone()
    return row["team"] if row else None


def _game(conn, party_id: int, *statuses: str) -> sqlite3.Row:
    game = current_game(conn, party_id)
    if not game:
        raise ActionError("Start a Peril board first.", "no_game")
    if statuses and game["status"] not in statuses:
        raise ActionError("That doesn't work right now.", "wrong_step", status=game["status"])
    return game


def _hide_double_troubles(conn, game_id: int) -> None:
    """Mark DOUBLE_TROUBLES clues, in different columns, lower rows more likely."""
    categories = [r["id"] for r in conn.execute(
        "SELECT id FROM peril_category WHERE game_id = ? ORDER BY col", (game_id,))]
    for category_id in random.sample(categories, min(DOUBLE_TROUBLES, len(categories))):
        row = random.choices(range(1, len(DD_ROW_WEIGHTS) + 1), weights=DD_ROW_WEIGHTS)[0]
        conn.execute(
            "UPDATE peril_clue SET double_trouble = 1 WHERE category_id = ? AND row = ?", (category_id, row)
        )


def _dd_max_wager(conn, game_id: int, team: int) -> int:
    """Up to the team's score, or DD_ALWAYS_ALLOWED if that's more."""
    return max(scores(conn, game_id).get(team, 0), DD_ALWAYS_ALLOWED)


def _next_team(conn, game: sqlite3.Row) -> int | None:
    """Who picks the next square: the last team to get one right, or the one the judge said since then."""
    row = conn.execute(
        "SELECT team FROM peril_score WHERE game_id = ? AND undone = 0 AND delta > 0 AND clue_id IS NOT NULL AND id > ?"
        " ORDER BY id DESC LIMIT 1", (game["id"], game["picker_since"])).fetchone()
    return row["team"] if row else game["picker"]


def _fill_column(conn, clues, game_id: int, col: int, level: str, skip: str | None = None) -> int:
    """Copy one random real category (never used before, no repeated name) into the board."""
    used = {r[0] for r in conn.execute("SELECT source_key FROM peril_category")}
    if skip:
        used.add(skip)
    names = {r[0].casefold() for r in conn.execute(
        "SELECT name FROM peril_category WHERE game_id = ?", (game_id,))}
    pick = next((c for c in shuffled(clues, "category", level) if c["key"] not in used and c["name"].casefold() not in names), None)
    if not pick:
        raise ActionError("Ran out of new categories. Try another difficulty.", "no_categories")
    category_id = conn.execute(
        "INSERT INTO peril_category (game_id, col, source_key, level, name, note) VALUES (?, ?, ?, ?, ?, ?)",
        (game_id, col, pick["key"], pick["level"], pick["name"], pick["note"]),
    ).lastrowid
    for clue in clues.execute("SELECT * FROM clue WHERE category_id = ? ORDER BY row LIMIT ?", (pick["id"], len(ROW_VALUES))):
        conn.execute(
            "INSERT INTO peril_clue (category_id, row, value, text, response) VALUES (?, ?, ?, ?, ?)",
            (category_id, clue["row"], ROW_VALUES[clue["row"] - 1], clue["text"], clue["response"]),
        )
    return category_id


def _finish_clue(conn, game_id: int, clue_id: int) -> None:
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


def _reading_seconds(conn, clue_id: int) -> float:
    """Roughly how long the room takes to read the clue out loud."""
    text = conn.execute("SELECT text FROM peril_clue WHERE id = ?", (clue_id,)).fetchone()["text"]
    return round(len(text.split()) / READING_WORDS_PER_SECOND, 1)


def _buzz_seconds_left(game: sqlite3.Row, clamp: bool = True) -> float:
    """Seconds until the buzz window closes. Unclamped, it goes negative once closed."""
    left = BUZZ_SECONDS - (now() - game["buzzers_opened_at"])
    return max(left, 0.0) if clamp else left


def _seconds_left(conn, started_at: str | None) -> int:
    if not started_at:
        return FINAL_SECONDS
    elapsed = conn.execute("SELECT strftime('%s', 'now') - strftime('%s', ?)", (started_at,)).fetchone()[0]
    return max(FINAL_SECONDS - int(elapsed), 0)


def _final_scored(conn, game_id: int, team: int) -> bool:
    return conn.execute(
        "SELECT 1 FROM peril_score WHERE game_id = ? AND team = ? AND clue_id IS NULL AND undone = 0 AND fix = 0",
        (game_id, team),
    ).fetchone() is not None


def _team_name(conn, game_id: int, team) -> str:
    """The team's name, or an ActionError if this game has no such team."""
    row = conn.execute(
        "SELECT name FROM peril_team WHERE game_id = ? AND team = ?", (game_id, team)
    ).fetchone()
    if not row:
        raise ActionError("There's no such team.", "bad_team")
    return row["name"]


def _default_name(number: int) -> str:
    """Team 1 is "Blue", team 2 "Red" and so on, matching their colors."""
    return TEAM_COLORS[number - 1] if number <= len(TEAM_COLORS) else f"Team {number}"


def _free_default_name(conn, game_id: int, number: int) -> str:
    """The team's color, or "Team 7" and up if a team already has that name."""
    taken = {t["name"].casefold() for t in teams(conn, game_id)}
    if _default_name(number).casefold() not in taken:
        return _default_name(number)
    number = len(TEAM_COLORS) + 1
    while f"Team {number}".casefold() in taken:
        number += 1
    return f"Team {number}"


def _check_difficulty(difficulty: str) -> None:
    if difficulty not in DIFFICULTY_LEVELS:
        raise ActionError("Difficulty must be easier, mixed or harder.", "bad_difficulty")


def _clean_team_name(conn, game_id: int, raw: str | None, team: int | None = None) -> str:
    """Trim the name and check it: not empty, not too long, not another team's name."""
    name = " ".join((raw or "").split())
    if not name:
        raise ActionError("Give the team a name.", "bad_name")
    if len(name) > NAME_MAX:
        raise ActionError(f"Keep team names to {NAME_MAX} characters.", "bad_name")
    for other in teams(conn, game_id):
        if other["team"] != team and other["name"].casefold() == name.casefold():
            raise ActionError(f"There's already a team called {other['name']}.", "bad_name")
    return name
