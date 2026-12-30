"""Every tap on the tablet or a phone is an action here: which ones there are, when they
count, and Undo.
"""

from __future__ import annotations

import inspect
import json
import sqlite3

from .. import clock
from ..db import transaction
from ..party import ActionError, log_event
from . import draw, final, games_list, matches, people, rounds, setup, spotlight
from .document import DRAWING, current, from_saved

UNDO_MAX = 50

# Where the night goes once the TV has finished a show.
AFTER_DRAWING = {"captains": "draft", "dealing": "teams", "group": "group_play", "games": "veto", "names": "ready",
                 "awards": "finalists", "finalists": "final_pick"}


def show_over(night):
    """The TV finished its show, or someone tapped Skip."""
    was = night["phase"]
    if was == "captains":
        return setup.start_draft(night)
    if was == "names":
        night["met"] = sorted({*night["met"], *(pair for m in night["matches"] for pair in draw.pairs(m))})
    night["phase"] = AFTER_DRAWING[was]


def note_opened(night, game="", game_id=None):
    """One of our own games is on the TV now: the night waits while it's played (routes.py opens it)."""
    night["opened"] = {"game": game, "id": game_id}


def close_game(night):
    night["opened"] = None


# action -> (the phases it belongs to, or None for any; what it does; its name on the Undo
# button). None: only what's on the TV changes, so Undo skips it. Anything that lasts needs
# a name, or Undo would quietly take it back along with the step before.
ACTIONS = {
    # any time
    "add_player": (None, people.add_player, "a new player"),
    "rename_player": (None, people.rename_player, "a new name"),
    "move_player": (None, people.move_player, "a move to another team"),
    "skip_round": (None, people.skip_round, "who sits out"),
    "go_home": (None, people.go_home, "who went home"),
    "name_team": (None, setup.name_team, "a team's name"),
    "add_game": (None, games_list.add_game, "a new game"),
    # before the first round
    "remove_player": (("lobby", "plan"), people.remove_player, "a player removed"),
    "plan": (("lobby",), setup.everyone_is_here, "the list of players"),
    "cadence": (("plan",), setup.set_cadence, "the order of the rounds"),
    "flip_round": (("plan",), setup.flip_round, "a change to a round"),
    "kind": (("plan",), setup.flip_kind, "the kinds of match"),
    "teams_by": (("plan",), setup.teams_by, "how teams are picked"),
    "count_teams": (("plan",), setup.count_teams, "the number of teams"),
    "captain": (("plan",), setup.tap_captain, "a captain"),
    "captains": (("plan",), setup.draw_captains, "the captains"),
    "deal_teams": (("plan",), setup.deal_teams, "the teams"),
    "draft": (("draft",), setup.draft_player, "a pick"),
    "draft_rest": (("draft",), setup.draft_rest, "the rest of the draft"),
    "rounds": (("plan", "teams", "rest"), setup.set_rounds, "the number of rounds"),
    "start": (("teams",), rounds.next_round, "the start"),
    # a round, and the break after it
    "roll": (("call",), rounds.roll, "the roll"),
    "drawn": (DRAWING, show_over, None),
    "choose_group": (("call", "group_play"), rounds.choose_group, "the group game"),
    "side_won": (("group_play",), rounds.side_won, "the winner"),
    "no_winner": (("group_play",), rounds.no_winner, "the end of the game"),
    "more_time": (("rest",), rounds.more_time, "five more minutes"),
    "call_back": (("rest",), rounds.call_back, "the call back"),
    "rest_over": (("rest",), rounds.rest_over, "the end of the break"),
    # a round of challenges
    "veto": (("veto",), matches.veto, "the veto"),
    "names": (("veto",), matches.names_up, "the names"),
    "reroll": (("ready",), matches.reroll, "the re-roll"),
    "stand_in": (("ready", "play"), matches.stand_in, "the stand-in"),
    "clock": (("ready",), matches.start_clock, "the clock"),
    "won": (("play",), matches.won, "a winner"),
    "vote": (("play",), matches.vote, "the last vote"),
    "count_votes": (("play",), matches.count_votes, None),     # part of the last vote: Undo takes both back
    "next_wave": (("play",), rounds.next_wave, "the end of this half"),
    # what has the TV
    "spotlight": (("play",), spotlight.give_tv, None),
    "another": (("play",), spotlight.another, None),
    "timer": (("play",), spotlight.timer, None),
    "board": (("play",), spotlight.back_to_board, None),
    "opened": (("group_play", "play"), note_opened, None),
    "close_game": (None, close_game, None),
    # the end
    "final_game": (("final_pick",), final.final_game, "the final's game"),
    "final_draw": (("final_pick",), final.final_draw, "the final's game"),
    "crown": (("final_play",), final.crown, "the winner"),
}


def act(conn: sqlite3.Connection, party_id: int, action: str, at: int | None = None, **args) -> dict:
    """One tap. Changes the night and saves it, or raises ActionError and changes nothing.

    args it doesn't take, or that are None, are left out."""
    found = current(conn, party_id)
    if not found:
        raise ActionError("There's no night yet.", "no_night")
    night_id, night = found
    if action == "undo":
        return _undo(conn, party_id, night_id, night)
    if action not in ACTIONS:
        raise ActionError(f"Unknown action {action}.", "bad_action")
    phases, change, label = ACTIONS[action]
    if (at is not None and at != night["at"]) or (phases and night["phase"] not in phases):
        raise ActionError("The night has moved on.", "moved_on")
    before, was = json.dumps(night), night["phase"]
    try:
        takes = inspect.signature(change).parameters
        change(night, **{k: v for k, v in args.items() if k in takes and v is not None})
    except draw.NoGame as err:
        raise ActionError(str(err), "no_game") from None
    if night["phase"] != was:
        night["at"] += 1
    after = json.dumps(night)
    with transaction(conn):
        if label:
            conn.execute("INSERT INTO night_undo (night_id, label, state) VALUES (?, ?, ?)", (night_id, label, before))
            conn.execute("DELETE FROM night_undo WHERE night_id = ? AND id NOT IN"
                         " (SELECT id FROM night_undo WHERE night_id = ? ORDER BY id DESC LIMIT ?)",
                         (night_id, night_id, UNDO_MAX))
        conn.execute("UPDATE night SET state = ? WHERE id = ?", (after, night_id))
        log_event(conn, party_id, f"night_{action}", label or action)
    return night


def _undo(conn, party_id: int, night_id: int, night: dict) -> dict:
    row = conn.execute("SELECT id, label, state FROM night_undo WHERE night_id = ? ORDER BY id DESC LIMIT 1",
                       (night_id,)).fetchone()
    if not row:
        raise ActionError("Nothing to undo.", "nothing")
    if night["phase"] in DRAWING:
        raise ActionError("Wait for the TV to finish.", "drawing")
    back = from_saved(row["state"])
    back["at"] = night["at"] + 1                         # a new step: what the screens show now is stale
    back["spin"] = back["said"] = None
    if back["phase"] == "rest":
        back["until"] = max(back["until"], clock.now() + 60)   # not straight back out of the break
    with transaction(conn):
        conn.execute("DELETE FROM night_undo WHERE id = ?", (row["id"],))
        conn.execute("UPDATE night SET state = ? WHERE id = ?", (json.dumps(back), night_id))
        log_event(conn, party_id, "night_undo", f"Took back: {row['label']}")
    return back
