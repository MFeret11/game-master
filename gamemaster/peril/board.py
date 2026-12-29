"""Making a Peril board: a new game, its categories, its difficulty and its Double Troubles."""

from __future__ import annotations

import random

from ..db import transaction
from ..party import ActionError, log_event
from ..team_names import from_other_game
from .clues import EASY, is_easy, shuffled
from .game import MIN_TEAMS, ROW_VALUES, current_game, default_name, open_game, teams
from .teams import insert_team


# 5 categories of 4 clues: 20 is a good length for a party (the show's 30 dragged on the
# test night). Every real category has 5 clues; the last, hardest one is left out.
COLUMNS = 5
DOUBLE_TROUBLES = 2                         # per board, in different columns
DD_ROW_WEIGHTS = (0, 1, 3, 3)             # how likely each row ($200 ... $800) is to hide one
# Where each difficulty gets its columns: the hand-picked easy list (clues.EASY_FILE), or
# the show's first ("single") and second ("double") rounds, which are hard for a party.
DIFFICULTY_LEVELS = {
    "easier": [EASY] * COLUMNS,
    "mixed": [EASY] * 3 + ["single"] * 2,
    "harder": ["single"] * 3 + ["double"] * 2,
}
DEFAULT_DIFFICULTY = "easier"


def new_game(conn, clues, party_id: int, difficulty: str = DEFAULT_DIFFICULTY, fresh_names: bool = False) -> int:
    """Start a fresh game in setup, with a random board. Keeps the last game's teams
    (or Household Quarrel's names, if they're newer: see team_names.py).

    fresh_names: as many teams, but back to their colors' names.
    """
    _check_difficulty(difficulty)
    last = current_game(conn, party_id)
    numbers = [t["team"] for t in teams(conn, last["id"])] if last else list(range(1, MIN_TEAMS + 1))
    names = [default_name(n) for n in numbers] if fresh_names else next_names(conn, party_id)
    with transaction(conn):
        game_id = conn.execute(
            "INSERT INTO peril_game (party_id, difficulty) VALUES (?, ?)", (party_id, difficulty)
        ).lastrowid
        for number, name in zip(numbers, names):
            insert_team(conn, game_id, number, name)
        levels = DIFFICULTY_LEVELS[difficulty][:]
        random.shuffle(levels)   # so the harder columns aren't always on the right
        for col, level in enumerate(levels):
            _fill_column(conn, clues, game_id, col, level)
        if last and not last["double_troubles"]:     # played without them last time: the same again
            conn.execute("UPDATE peril_game SET double_troubles = 0 WHERE id = ?", (game_id,))
        else:
            _hide_double_troubles(conn, game_id)
        log_event(conn, party_id, "peril_new", "Peril! A new board is ready")
    return game_id


def next_names(conn, party_id: int) -> list[str]:
    """The team names a new game would keep."""
    last = current_game(conn, party_id)
    own = [t["name"] for t in teams(conn, last["id"])] if last else [default_name(n) for n in range(1, MIN_TEAMS + 1)]
    return from_other_game(conn, party_id, "peril") or own


def reroll(conn, clues, party_id: int, col: int) -> None:
    """Swap one category for another of the same difficulty (setup only)."""
    game = open_game(conn, party_id, "setup")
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
        log_event(conn, party_id, "peril_reroll", f"New category: column {col + 1}")


def set_difficulty(conn, clues, party_id: int, difficulty: str) -> None:
    """Change difficulty before the board starts. Makes a new board, keeping the teams."""
    game = open_game(conn, party_id, "setup")
    _check_difficulty(difficulty)
    if difficulty != game["difficulty"]:
        new_game(conn, clues, party_id, difficulty)


def _check_difficulty(difficulty: str) -> None:
    if difficulty not in DIFFICULTY_LEVELS:
        raise ActionError("Difficulty must be easier, mixed or harder.", "bad_difficulty")


def set_double_troubles(conn, party_id: int, on: bool) -> None:
    """Play with or without Double Troubles (setup only)."""
    game = open_game(conn, party_id, "setup")
    with transaction(conn):
        conn.execute("UPDATE peril_game SET double_troubles = ? WHERE id = ?", (int(on), game["id"]))
        conn.execute("UPDATE peril_clue SET double_trouble = 0 WHERE category_id IN"
                     " (SELECT id FROM peril_category WHERE game_id = ?)", (game["id"],))
        if on:
            _hide_double_troubles(conn, game["id"])
        log_event(conn, party_id, "peril_double_troubles", f"Double Troubles {'on' if on else 'off'}")


def _hide_double_troubles(conn, game_id: int) -> None:
    """Mark DOUBLE_TROUBLES clues, in different columns, lower rows more likely."""
    categories = [r["id"] for r in conn.execute(
        "SELECT id FROM peril_category WHERE game_id = ? ORDER BY col", (game_id,))]
    for category_id in random.sample(categories, min(DOUBLE_TROUBLES, len(categories))):
        row = random.choices(range(1, len(DD_ROW_WEIGHTS) + 1), weights=DD_ROW_WEIGHTS)[0]
        conn.execute(
            "UPDATE peril_clue SET double_trouble = 1 WHERE category_id = ? AND row = ?", (category_id, row)
        )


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
