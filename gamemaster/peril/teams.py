"""Peril's teams: adding, removing, renaming, and the ones the controllers picked."""

from __future__ import annotations

from ..db import transaction
from ..party import ActionError, log_event
from ..team_names import NAME_MAX, TEAM_COLORS
from .game import MAX_TEAMS, MIN_TEAMS, default_name, open_game, team_name, teams


def add_team(conn, party_id: int, name: str | None = None) -> None:
    """Add a team (setup only), in the first color nobody has. With no name it's called by its color."""
    game = open_game(conn, party_id, "setup")
    taken = {t["team"] for t in teams(conn, game["id"])}
    if len(taken) >= MAX_TEAMS:
        raise ActionError(f"{MAX_TEAMS} teams at most.", "too_many_teams")
    number = next(n for n in range(1, MAX_TEAMS + 1) if n not in taken)
    name = clean_team_name(conn, game["id"], name) if name else free_default_name(conn, game["id"], number)
    with transaction(conn):
        insert_team(conn, game["id"], number, name)
        log_event(conn, party_id, "peril_team_add", f"Peril: {name} joined")


def insert_team(conn, game_id: int, number: int, name: str) -> None:
    conn.execute("INSERT INTO peril_team (game_id, team, name) VALUES (?, ?, ?)", (game_id, number, name))


def remove_team(conn, party_id: int, team: int) -> None:
    """Remove a team (setup only, so nobody has points yet). The others keep their numbers,
    which are their colors and what their controllers are set to."""
    game = open_game(conn, party_id, "setup")
    name = team_name(conn, game["id"], team)
    if len(teams(conn, game["id"])) <= MIN_TEAMS:
        raise ActionError(f"Peril needs at least {MIN_TEAMS} teams.", "too_few_teams")
    with transaction(conn):
        conn.execute("DELETE FROM peril_team WHERE game_id = ? AND team = ?", (game["id"], team))
        log_event(conn, party_id, "peril_team_remove", f"Peril: {name} left")


def pick_teams(conn, party_id: int, picked: list[int], drop_empty: bool = False) -> None:
    """The teams the controllers picked are in the game (setup only).

    drop_empty: a team nobody picked goes, if it only ever had its color's name. So Blue
    and Green play without an empty Red between them.
    """
    game = open_game(conn, party_id, "setup")
    picked = sorted({n for n in picked if 1 <= n <= MAX_TEAMS})
    before = [t["team"] for t in teams(conn, game["id"])]
    with transaction(conn):
        for number in picked:
            if number not in before:
                insert_team(conn, game["id"], number, free_default_name(conn, game["id"], number))
        if drop_empty and len(picked) >= MIN_TEAMS:
            for t in teams(conn, game["id"]):
                if t["team"] not in picked and t["name"] == default_name(t["team"]):
                    conn.execute("DELETE FROM peril_team WHERE game_id = ? AND team = ?", (game["id"], t["team"]))
        after = [t["team"] for t in teams(conn, game["id"])]
        if after != before:
            log_event(conn, party_id, "peril_team_add",
                   "Peril: " + ", ".join(t["name"] for t in teams(conn, game["id"])) + " are in")


def rename_team(conn, party_id: int, team: int, name: str) -> None:
    """Rename a team. Works any time, even mid-game."""
    game = open_game(conn, party_id)
    team_name(conn, game["id"], team)   # checks the team exists
    clean = clean_team_name(conn, game["id"], name, team)
    with transaction(conn):
        conn.execute(
            "UPDATE peril_team SET name = ? WHERE game_id = ? AND team = ?", (clean, game["id"], team)
        )
        log_event(conn, party_id, "peril_names", f"Peril: team {team} is now {clean}")


def free_default_name(conn, game_id: int, number: int) -> str:
    """The team's color, or "Team 7" and up if a team already has that name."""
    taken = {t["name"].casefold() for t in teams(conn, game_id)}
    if default_name(number).casefold() not in taken:
        return default_name(number)
    number = len(TEAM_COLORS) + 1
    while f"Team {number}".casefold() in taken:
        number += 1
    return f"Team {number}"


def clean_team_name(conn, game_id: int, raw: str | None, team: int | None = None) -> str:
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
