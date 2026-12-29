"""The party in progress, and its log.

Every action is one database transaction that also writes an event and bumps
party.version (SPEC §7, §7.1). Screens never hold state of their own: they draw
whatever the server sends, so a refresh or a reconnect can't lose anything.
"""

from __future__ import annotations

import json
import re
import secrets
import sqlite3

from .db import transaction

# No I, L, O or 0/1 lookalikes, so a code read off the TV is hard to mistype.
ROOM_CODE_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ"
NAME_MAX = 20


class ActionError(Exception):
    """A refused action, with a message a phone can show as is."""

    def __init__(self, message: str, code: str = "refused", **extra):
        super().__init__(message)
        self.message = message
        self.code = code
        self.extra = extra


def clean_name(raw: str) -> str:
    name = re.sub(r"\s+", " ", raw or "").strip()
    if not name:
        raise ActionError("Type your name first.", "bad_name")
    if len(name) > NAME_MAX:
        raise ActionError(f"Keep it to {NAME_MAX} characters.", "bad_name")
    return name


# Party ----------------------------------------------------------------------


def current_party(conn: sqlite3.Connection) -> sqlite3.Row:
    """The party in progress, created on first start."""
    row = conn.execute(
        "SELECT * FROM party WHERE status != 'finished' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if row:
        return row
    code = "".join(secrets.choice(ROOM_CODE_LETTERS) for _ in range(4))
    with transaction(conn):
        party_id = conn.execute("INSERT INTO party (room_code) VALUES (?)", (code,)).lastrowid
        _event(conn, party_id, None, "party_started", "The party is open")
    return conn.execute("SELECT * FROM party WHERE id = ?", (party_id,)).fetchone()


def snapshot(conn: sqlite3.Connection, party_id: int) -> dict:
    """What every screen gets besides the games: the version, so an old snapshot can be told from a new one."""
    return {"version": conn.execute("SELECT version FROM party WHERE id = ?", (party_id,)).fetchone()["version"]}


# Internals ------------------------------------------------------------------


def _event(conn, party_id, player_id, kind, text, data=None) -> None:
    """Log an action and bump the party version. Call inside a transaction."""
    conn.execute(
        "INSERT INTO event (party_id, player_id, kind, text, data) VALUES (?, ?, ?, ?, ?)",
        (party_id, player_id, kind, text, json.dumps(data or {})),
    )
    conn.execute("UPDATE party SET version = version + 1 WHERE id = ?", (party_id,))
