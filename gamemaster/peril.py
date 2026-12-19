"""Peril: two or more teams, one board, buzzers (SPEC §6).

The night's other games run by hand this year, so this works on its own: no
players needed, just teams named at the start. Teams are numbered 1, 2, 3...
within a game, and every buzz and score refers to that number.

How a clue goes:
    open      the clue is on the TV, every buzzer is live until the buzz window
              runs out (time to read the clue, then BUZZ_SECONDS)
    buzzed    one team rang in first and gives ONE answer out loud, with
              ANSWER_SECONDS on the clock (shown only: the laptop still judges)

A Double Trouble starts at "wager" instead: the clue stays hidden while the laptop
picks the team that plays it and enters their wager. Then it goes straight to
"buzzed" for that team (no buzzers), and right or wrong is worth the wager.
    revealed  the correct response is on the TV; the laptop marks it
              right (+value) or wrong (-value), or "no points" if nobody buzzed

Every action is one transaction that bumps the party version (via party._event),
so every screen redraws and a restart loses nothing.
"""

from __future__ import annotations

import random
import sqlite3
import time

from .db import transaction
from .party import ActionError, _event

MIN_TEAMS = 2
MAX_TEAMS = 6                             # six colors, six laptop keys (1-6)
# A new team is named after its color (team-1 ... team-6 in styles.css), so
# nobody has to type at the start. Anyone can rename a team from a phone.
TEAM_COLORS = ("Blue", "Red", "Green", "Purple", "Orange", "Pink")
COLUMNS = 6
ROW_VALUES = (200, 400, 600, 800, 1000)   # what the board shows, whatever it was on air
WRONG_LOSES_POINTS = True                 # the TV rule: a wrong answer costs the value
NAME_MAX = 16                             # fits a score box on the TV
FINAL_SECONDS = 30                        # think music length
READING_WORDS_PER_SECOND = 2              # the room reads the clue before buzzing (a party reads slower than the show)
BUZZ_SECONDS = 10                         # after reading (the show gives about 5; friends asked for more)
ANSWER_SECONDS = 11                       # after a buzz (the show gives about 5; friends asked for more)
BUZZ_GRACE_SECONDS = 0.5                  # a phone's buzz can take a moment to arrive

DOUBLE_TROUBLES = 2                         # per board, in different columns
DD_ROW_WEIGHTS = (0, 1, 3, 3, 3)          # how likely each row ($200 ... $1000) is to hide one
DD_MIN_WAGER = 5

now = time.time                           # swapped out in tests

# Which real rounds each difficulty draws its columns from.
DIFFICULTY_LEVELS = {
    "easier": ["single"] * 6,
    "mixed": ["single"] * 3 + ["double"] * 3,   # the default: relatively hard
    "harder": ["double"] * 6,
}
DEFAULT_DIFFICULTY = "mixed"


# Making a board ---------------------------------------------------------------


def new_game(conn, clues, party_id: int, difficulty: str = DEFAULT_DIFFICULTY) -> int:
    """Start a fresh game in setup, with a random board. Keeps the last game's teams."""
    _check_difficulty(difficulty)
    last = current_game(conn, party_id)
    names = [t["name"] for t in teams(conn, last["id"])] if last else []
    names = names or [_default_name(n) for n in range(1, MIN_TEAMS + 1)]
    with transaction(conn):
        game_id = conn.execute(
            "INSERT INTO peril_game (party_id, difficulty) VALUES (?, ?)", (party_id, difficulty)
        ).lastrowid
        for number, name in enumerate(names, start=1):
            conn.execute(
                "INSERT INTO peril_team (game_id, team, name) VALUES (?, ?, ?)", (game_id, number, name)
            )
        levels = DIFFICULTY_LEVELS[difficulty][:]
        random.shuffle(levels)   # so the harder columns aren't always on the right
        for col, level in enumerate(levels):
            _fill_column(conn, clues, game_id, col, level)
        _hide_double_troubles(conn, game_id)
        _event(conn, party_id, None, "peril_new", "Peril! A new board is ready")
    return game_id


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
        new_id = _fill_column(conn, clues, game["id"], col, category["level"], skip=category["source_key"])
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


# Teams ----------------------------------------------------------------------------


def add_team(conn, party_id: int, name: str | None = None) -> None:
    """Add a team (setup only). With no name it's "Team 3" and so on."""
    game = _game(conn, party_id, "setup")
    count = len(teams(conn, game["id"]))
    if count >= MAX_TEAMS:
        raise ActionError(f"{MAX_TEAMS} teams at most.", "too_many_teams")
    number = count + 1
    name = _clean_team_name(conn, game["id"], name) if name else _free_default_name(conn, game["id"], number)
    with transaction(conn):
        conn.execute(
            "INSERT INTO peril_team (game_id, team, name) VALUES (?, ?, ?)", (game["id"], number, name)
        )
        _event(conn, party_id, None, "peril_team_add", f"Peril: {name} joined")


def remove_team(conn, party_id: int, team: int) -> None:
    """Remove a team (setup only, so nobody has points yet). Later teams move up a number."""
    game = _game(conn, party_id, "setup")
    name = _team_name(conn, game["id"], team)
    if len(teams(conn, game["id"])) <= MIN_TEAMS:
        raise ActionError(f"Peril needs at least {MIN_TEAMS} teams.", "too_few_teams")
    with transaction(conn):
        conn.execute("DELETE FROM peril_team WHERE game_id = ? AND team = ?", (game["id"], team))
        # One at a time, lowest first, so UNIQUE (game_id, team) never clashes.
        later = conn.execute(
            "SELECT id FROM peril_team WHERE game_id = ? AND team > ? ORDER BY team", (game["id"], team)
        ).fetchall()
        for row in later:
            conn.execute("UPDATE peril_team SET team = team - 1 WHERE id = ?", (row["id"],))
        # A team still called by its color moved to a new color: rename it to match.
        for t in teams(conn, game["id"]):
            if t["name"] in TEAM_COLORS and t["name"] != _default_name(t["team"]):
                taken = {x["name"] for x in teams(conn, game["id"])}
                if _default_name(t["team"]) not in taken:
                    conn.execute(
                        "UPDATE peril_team SET name = ? WHERE game_id = ? AND team = ?",
                        (_default_name(t["team"]), game["id"], t["team"]),
                    )
        _event(conn, party_id, None, "peril_team_remove", f"Peril: {name} left")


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
                " buzzers_opened_at = ?, buzzed_at = NULL WHERE id = ?",
                (clue_id, now(), game["id"]),
            )
            _event(conn, party_id, None, "peril_clue", f"Peril: ${clue['value']} clue")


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


def buzz(conn, party_id: int, team: int) -> bool:
    """First team in gets it. Returns False (and changes nothing) for any later buzz."""
    with transaction(conn):
        game = current_game(conn, party_id)
        if not game or game["status"] != "board" or game["clue_phase"] != "open":
            return False
        name = _team_name(conn, game["id"], team)
        if _buzz_seconds_left(conn, game, clamp=False) + BUZZ_GRACE_SECONDS <= 0:
            return False   # too late: the buzz window closed
        conn.execute(
            "UPDATE peril_game SET clue_phase = 'buzzed', buzzed_team = ?, buzzed_at = ? WHERE id = ?",
            (team, now(), game["id"]),
        )
        _event(conn, party_id, None, "peril_buzz", f"{name} buzzed in")
    return True


def clear_buzz(conn, party_id: int) -> None:
    """An accidental buzz: open the buzzers again, with a fresh BUZZ_SECONDS (the clue's been read).

    On a Double Trouble it goes back to choosing the team and wager instead.
    """
    game = _game(conn, party_id, "board")
    if game["clue_phase"] != "buzzed":
        raise ActionError("Nobody has buzzed.", "wrong_step")
    if game["dd_wager"] is not None:
        with transaction(conn):
            conn.execute(
                "UPDATE peril_game SET clue_phase = 'wager', buzzed_team = NULL, buzzed_at = NULL,"
                " dd_wager = NULL WHERE id = ?",
                (game["id"],),
            )
            _event(conn, party_id, None, "peril_dd_change", "Double Trouble: changing the team or wager")
        return
    reading = _reading_seconds(conn, game["clue_id"])
    with transaction(conn):
        conn.execute(
            "UPDATE peril_game SET clue_phase = 'open', buzzed_team = NULL, buzzed_at = NULL,"
            " buzzers_opened_at = ? WHERE id = ?",
            (now() - reading, game["id"]),
        )
        _event(conn, party_id, None, "peril_unbuzz", "Buzzers open again")


def reveal(conn, party_id: int) -> None:
    game = _game(conn, party_id, "board")
    if game["clue_phase"] not in ("open", "buzzed"):
        raise ActionError("There's no clue to reveal.", "wrong_step")
    with transaction(conn):
        conn.execute("UPDATE peril_game SET clue_phase = 'revealed' WHERE id = ?", (game["id"],))
        _event(conn, party_id, None, "peril_reveal", "Peril: the answer is up")


def judge(conn, party_id: int, right: bool) -> None:
    """Mark the team that buzzed right or wrong, after the reveal."""
    game = _game(conn, party_id, "board")
    if game["clue_phase"] != "revealed" or not game["buzzed_team"]:
        raise ActionError("Reveal the answer first, after someone buzzes.", "wrong_step")
    clue = conn.execute("SELECT * FROM peril_clue WHERE id = ?", (game["clue_id"],)).fetchone()
    team = game["buzzed_team"]
    worth = game["dd_wager"] if game["dd_wager"] is not None else clue["value"]
    delta = worth if right else (-worth if WRONG_LOSES_POINTS else 0)
    with transaction(conn):
        if delta:
            conn.execute(
                "INSERT INTO peril_score (game_id, team, delta, clue_id) VALUES (?, ?, ?, ?)",
                (game["id"], team, delta, clue["id"]),
            )
        _finish_clue(conn, game["id"], clue["id"])
        sign = "+" if delta >= 0 else "−"
        _event(conn, party_id, None, "peril_score",
               f"{_team_name(conn, game['id'], team)} {sign}${abs(delta)}")


def no_points(conn, party_id: int) -> None:
    """Nobody buzzed (or nobody knew): back to the board."""
    game = _game(conn, party_id, "board")
    if game["clue_phase"] != "revealed" or game["buzzed_team"]:
        raise ActionError("Reveal the answer first. If someone buzzed, mark them right or wrong.",
                          "wrong_step")
    with transaction(conn):
        _finish_clue(conn, game["id"], game["clue_id"])
        _event(conn, party_id, None, "peril_pass", "Nobody got that one")


def undo(conn, party_id: int) -> None:
    """Take back the last score: the clue (or Final Peril) comes back to be marked again."""
    game = _game(conn, party_id)
    last = conn.execute(
        "SELECT * FROM peril_score WHERE game_id = ? AND undone = 0 ORDER BY id DESC LIMIT 1",
        (game["id"],),
    ).fetchone()
    if not last:
        raise ActionError("Nothing to undo.", "nothing_to_undo")
    if last["clue_id"] is not None and (game["status"] != "board" or game["clue_id"] is not None):
        raise ActionError("Undo works from the board, with no clue open.", "wrong_step")
    with transaction(conn):
        conn.execute("UPDATE peril_score SET undone = 1 WHERE id = ?", (last["id"],))
        if last["clue_id"] is not None:
            conn.execute("UPDATE peril_clue SET done = 0 WHERE id = ?", (last["clue_id"],))
            double_trouble = conn.execute(
                "SELECT double_trouble FROM peril_clue WHERE id = ?", (last["clue_id"],)).fetchone()[0]
            conn.execute(
                "UPDATE peril_game SET clue_id = ?, clue_phase = 'revealed', buzzed_team = ?, dd_wager = ?"
                " WHERE id = ?",
                (last["clue_id"], last["team"], abs(last["delta"]) if double_trouble else None, game["id"]),
            )
        else:
            conn.execute(
                "UPDATE peril_game SET status = 'final', final_phase = 'revealed' WHERE id = ?",
                (game["id"],),
            )
        _event(conn, party_id, None, "peril_undo", f"Undid {_team_name(conn, game['id'], last['team'])}'s last score")


# Final Peril -----------------------------------------------------------------


def start_final(conn, clues, party_id: int) -> None:
    """Show the Final Peril category. Allowed any time on the board (parties run late)."""
    game = _game(conn, party_id, "board")
    if game["clue_id"] is not None:
        raise ActionError("Finish the clue on screen first.", "clue_open")
    used = {r[0] for r in conn.execute("SELECT final_key FROM peril_game WHERE final_key IS NOT NULL")}
    rows = clues.execute("SELECT * FROM final ORDER BY random() LIMIT 20").fetchall()
    final = next((r for r in rows if r["key"] not in used), None)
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
        phase = game["clue_phase"]
        double_trouble = bool(row["double_trouble"])
        answer_seconds = ANSWER_SECONDS + (_reading_seconds(conn, row["id"]) if double_trouble else 0)
        clue = {
            "id": row["id"], "category": row["category"], "note": row["note"], "value": row["value"],
            # Hidden while a Double Trouble's wager is being chosen, like on the show.
            "text": row["text"] if phase != "wager" else None,
            "phase": phase, "buzzed": game["buzzed_team"],
            "double_trouble": double_trouble,
            "wager": game["dd_wager"],
            # Wager limits for each team, and a suggestion: the last team to get one right.
            "wager_limits": [
                {"team": t["team"], "min": DD_MIN_WAGER, "max": _dd_max_wager(conn, game["id"], t["team"])}
                for t in teams(conn, game["id"])
            ] if phase == "wager" else None,
            "suggested_team": _last_right_team(conn, game["id"]) if phase == "wager" else None,
            "response": row["response"] if game["clue_phase"] == "revealed" else None,
            # Timers, counted on the server so every screen agrees. Screens count down locally.
            "buzz_seconds": _reading_seconds(conn, row["id"]) + BUZZ_SECONDS,
            "buzz_left": _buzz_seconds_left(conn, game) if game["clue_phase"] == "open" else None,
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
    can_undo = conn.execute(
        "SELECT 1 FROM peril_score WHERE game_id = ? AND undone = 0 LIMIT 1", (game["id"],)
    ).fetchone() is not None
    return {
        "id": game["id"],
        "status": game["status"],
        "difficulty": game["difficulty"],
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
        "can_undo": can_undo,
    }


# Internals ----------------------------------------------------------------------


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
    """Up to the team's score, or up to the board's top value if that's more (show rules)."""
    return max(scores(conn, game_id).get(team, 0), ROW_VALUES[-1])


def _last_right_team(conn, game_id: int) -> int | None:
    row = conn.execute(
        "SELECT team FROM peril_score WHERE game_id = ? AND undone = 0 AND delta > 0 AND clue_id IS NOT NULL"
        " ORDER BY id DESC LIMIT 1",
        (game_id,),
    ).fetchone()
    return row["team"] if row else None


def _fill_column(conn, clues, game_id: int, col: int, level: str, skip: str | None = None) -> int:
    """Copy one random real category (never used before, no repeated name) into the board."""
    used = {r[0] for r in conn.execute("SELECT source_key FROM peril_category")}
    if skip:
        used.add(skip)
    names = {r[0].casefold() for r in conn.execute(
        "SELECT name FROM peril_category WHERE game_id = ?", (game_id,))}
    candidates = clues.execute(
        "SELECT * FROM category WHERE level = ? ORDER BY random() LIMIT 50", (level,)
    ).fetchall()
    pick = next((c for c in candidates if c["key"] not in used and c["name"].casefold() not in names), None)
    if not pick:
        raise ActionError("Ran out of new categories. Try another difficulty.", "no_categories")
    category_id = conn.execute(
        "INSERT INTO peril_category (game_id, col, source_key, level, name, note) VALUES (?, ?, ?, ?, ?, ?)",
        (game_id, col, pick["key"], level, pick["name"], pick["note"]),
    ).lastrowid
    for clue in clues.execute("SELECT * FROM clue WHERE category_id = ? ORDER BY row", (pick["id"],)):
        conn.execute(
            "INSERT INTO peril_clue (category_id, row, value, text, response) VALUES (?, ?, ?, ?, ?)",
            (category_id, clue["row"], ROW_VALUES[clue["row"] - 1], clue["text"], clue["response"]),
        )
    return category_id


def _finish_clue(conn, game_id: int, clue_id: int) -> None:
    conn.execute("UPDATE peril_clue SET done = 1 WHERE id = ?", (clue_id,))
    conn.execute(
        "UPDATE peril_game SET clue_id = NULL, clue_phase = NULL, buzzed_team = NULL, dd_wager = NULL"
        " WHERE id = ?",
        (game_id,),
    )


def _reading_seconds(conn, clue_id: int) -> float:
    """Roughly how long the room takes to read the clue out loud."""
    text = conn.execute("SELECT text FROM peril_clue WHERE id = ?", (clue_id,)).fetchone()["text"]
    return round(len(text.split()) / READING_WORDS_PER_SECOND, 1)


def _buzz_seconds_left(conn, game: sqlite3.Row, clamp: bool = True) -> float:
    """Seconds until the buzz window closes. Unclamped, it goes negative once closed."""
    if game["buzzers_opened_at"] is None:   # a clue opened before timers existed
        return float(BUZZ_SECONDS)
    window = _reading_seconds(conn, game["clue_id"]) + BUZZ_SECONDS
    left = window - (now() - game["buzzers_opened_at"])
    return max(left, 0.0) if clamp else left


def _seconds_left(conn, started_at: str | None) -> int:
    if not started_at:
        return FINAL_SECONDS
    elapsed = conn.execute("SELECT strftime('%s', 'now') - strftime('%s', ?)", (started_at,)).fetchone()[0]
    return max(FINAL_SECONDS - int(elapsed), 0)


def _final_scored(conn, game_id: int, team: int) -> bool:
    return conn.execute(
        "SELECT 1 FROM peril_score WHERE game_id = ? AND team = ? AND clue_id IS NULL AND undone = 0",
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
