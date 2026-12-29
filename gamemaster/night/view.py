"""What the screens are sent: view() for all of them, secret() for the tablet only."""

from __future__ import annotations

import sqlite3

from .. import clock
from .document import DRAWING, current, is_group, scores, scores_hidden
from .final import final_games
from .rounds import JINGLE_SECONDS, SONG_SECONDS
from .setup import picking

def view(conn: sqlite3.Connection, party_id: int, has_song: bool = False) -> dict | None:
    """The night for every screen. Everyone gets the same, so nothing secret is in it: no
    votes, no answers (secret() has those), and no scores once they're hidden."""
    found = current(conn, party_id)
    if not found:
        return None
    night_id, night = found
    now, left = clock.now(), lambda until: None if until is None else max(0.0, round(until - now, 1))
    undo = conn.execute("SELECT label FROM night_undo WHERE night_id = ? ORDER BY id DESC LIMIT 1", (night_id,)).fetchone()
    hidden, points = scores_hidden(night), scores(night)
    spot = night["spot"]
    keep = ("phase", "at", "round", "rounds", "wave", "teams", "captains", "crews", "roller", "sides", "vetoed",
            "spin", "shown", "opened", "said", "awards", "finalists", "champion")
    return {
        **{key: night[key] for key in keep},
        "id": night_id,
        "players": [{**p, "points": None if hidden else points[i]} for i, p in enumerate(night["players"])],
        "pick": night["pick"] and _public(night["pick"]),
        "matches": [{**{k: m[k] for k in ("kind", "sides", "judges", "winner", "rerolled")},
                     "game": _public(m["game"]), "voted": [int(j) for j in m["votes"]]} for m in night["matches"]],
        "challenges": [{k: g[k] for k in ("name", "play", "used")} for g in night["challenges"]],
        "group_games": [{k: g[k] for k in ("name", "used")} for g in night["group_games"]],
        "drawing": night["phase"] in DRAWING,
        "group_round": is_group(night["round"]) if night["round"] else None,
        "next_is_group": is_group(night["round"] + 1),
        "last_round": night["round"] >= night["rounds"],
        "picking": picking(night) if night["phase"] == "draft" else None,
        "spot": spot and {"match": spot["match"], "n": spot["n"], "show": spot["show"], "has_secret": spot["secret"] is not None,
                          "can_change": bool(spot["show"] or spot["secret"]), "seconds": spot["seconds"],
                          "going": spot["until"] is not None,
                          "left": left(spot["until"]) if spot["until"] else spot["left"]},
        "left": left(night["until"]),
        "song": SONG_SECONDS if has_song else JINGLE_SECONDS,
        "own_song": has_song,
        "scores_hidden": hidden,
        "final_games": final_games(night) if night["phase"] == "final_pick" else [],
        "undo": undo["label"] if undo and night["phase"] not in DRAWING else None,
    }


def _public(game: dict) -> dict:
    return {k: game[k] for k in ("name", "rule", "judged", "opens", "place", "bag")}


def secret(conn: sqlite3.Connection, party_id: int) -> str | None:
    """What only the tablet shows for the match in the spotlight: an answer, a word to act out."""
    found = current(conn, party_id)
    return found[1]["spot"]["secret"] if found and found[1]["spot"] else None
