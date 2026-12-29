"""Peril: the clue import, the game rules, and the buzzers (SPEC §6).

Uses a small made-up clue file in the dataset's format, never real clues.
"""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from gamemaster import clock, peril, team_names
from gamemaster.app import create_app
from gamemaster.db import connect
from gamemaster.party import ActionError, current_party
from gamemaster.peril import clues

HEADER = "round\tclue_value\tdouble_trouble_value\tcategory\tcomments\tanswer\tquestion\tair_date\tnotes\n"


def category_rows(rnd, name, date, values, notes="", comments="", first_answer=None):
    rows = []
    for i, value in enumerate(values):
        answer = first_answer if (i == 0 and first_answer) else f"{name} clue {i + 1}"
        rows.append(f"{rnd}\t{value}\t0\t{name}\t{comments}\t{answer}\t{name} response {i + 1}\t{date}\t{notes}\n")
    return rows


def write_dataset(path):
    lines = [HEADER]
    for n in range(12):
        lines += category_rows(1, f"SINGLE {n}", f"2020-01-{n + 1:02d}", [200, 400, 600, 800, 1000])
        lines += category_rows(2, f"DOUBLE {n}", f"2020-01-{n + 1:02d}", [400, 800, 1200, 1600, 2000])
    for n in range(4):
        lines.append(f"3\t0\t0\tFINAL {n}\t\tFinal clue {n}\tFinal response {n}\t2021-02-{n + 1:02d}\t\n")
    # Should all be dropped:
    lines += category_rows(1, "TOO OLD", "2010-05-05", [200, 400, 600, 800, 1000])
    lines += category_rows(1, "TOURNAMENT", "2020-03-03", [200, 400, 600, 800, 1000], notes="Teen Tournament game 1.")
    lines += category_rows(1, "MISSING ONE", "2020-03-04", [200, 400, 600, 800])
    lines += category_rows(1, "VIDEO", "2020-03-05", [200, 400, 600, 800, 1000],
                           first_answer="(Sam of the Clue Crew shows a map.) This river")
    # Kept, with its quirks cleaned up:
    lines += category_rows(1, '\\"O" SAY\\"', "2020-03-06", [200, 400, 600, 800, 1000],
                           comments="(Alex: Each response starts with O.)")
    path.write_text("".join(lines), encoding="utf-8")


@pytest.fixture
def data_dir(tmp_path):
    tsv = tmp_path / "set.tsv"
    write_dataset(tsv)
    clues.import_tsv(tsv, tmp_path, source="test")
    return tmp_path


@pytest.fixture
def game(data_dir):
    conn = connect(data_dir / "gamemaster.db")
    clue_db = clues.open_clues(data_dir)
    party_id = current_party(conn)["id"]
    return conn, clue_db, party_id


def first_clue(conn, party_id, row=0):
    view = peril.view(conn, party_id)
    return view["categories"][0]["clues"][row]


# Import ----------------------------------------------------------------------


def test_import_keeps_only_full_recent_regular_categories(data_dir):
    db = sqlite3.connect(clues.db_path(data_dir))
    names = {r[0] for r in db.execute("SELECT name FROM category")}
    assert len([n for n in names if n.startswith("SINGLE")]) == 12
    assert not names & {"TOO OLD", "TOURNAMENT", "MISSING ONE", "VIDEO"}
    assert db.execute("SELECT COUNT(*) FROM final").fetchone()[0] == 4
    assert db.execute("SELECT COUNT(*) FROM clue").fetchone()[0] == 25 * 5


def test_import_cleans_escapes_and_host_notes(data_dir):
    db = sqlite3.connect(clues.db_path(data_dir))
    name, note = db.execute("SELECT name, note FROM category WHERE name LIKE '%SAY%'").fetchone()
    assert name == '"O" SAY"'
    assert note == "Each response starts with O."


# Board -----------------------------------------------------------------------


def test_harder_board_mixes_both_rounds_and_has_board_values(game):
    conn, db, party_id = game
    peril.new_game(conn, db, party_id, "harder")
    view = peril.view(conn, party_id)
    names = [c["name"] for c in view["categories"]]
    assert len(names) == 5
    assert sum(n.startswith("DOUBLE") for n in names) == 2
    assert all([c["value"] for c in cat["clues"]] == [200, 400, 600, 800] for cat in view["categories"])


def test_setup_never_sends_clue_text(game):
    conn, db, party_id = game
    peril.new_game(conn, db, party_id)
    view = peril.view(conn, party_id)
    assert "clue 1" not in str(view)
    assert view["clue"] is None


def test_reroll_swaps_one_category_for_a_new_one_of_the_same_level(game):
    conn, db, party_id = game
    peril.new_game(conn, db, party_id, "harder")
    before = [c["name"] for c in peril.view(conn, party_id)["categories"]]
    peril.reroll(conn, db, party_id, 2)
    after = [c["name"] for c in peril.view(conn, party_id)["categories"]]
    second_round = lambda name: name.startswith("DOUBLE")     # not every first-round one here is called SINGLE
    assert after[2] != before[2] and second_round(after[2]) == second_round(before[2])
    assert after[:2] == before[:2] and after[3:] == before[3:]
    assert len(set(after)) == 5


def test_categories_never_repeat_across_boards(game):
    conn, db, party_id = game
    seen = []
    for _ in range(2):
        peril.new_game(conn, db, party_id, "easier")
        seen += [c["name"] for c in peril.view(conn, party_id)["categories"]]
    assert len(seen) == len(set(seen)) == 10
    with pytest.raises(ActionError):  # only 13 single categories exist
        peril.new_game(conn, db, party_id, "easier")


# Teams -----------------------------------------------------------------------


def test_new_board_starts_with_two_teams_and_keeps_names(game):
    conn, db, party_id = game
    peril.new_game(conn, db, party_id)
    assert [t["name"] for t in peril.view(conn, party_id)["teams"]] == ["Blue", "Red"]
    peril.add_team(conn, party_id, "Owls")
    peril.rename_team(conn, party_id, 1, "  Sharks   FC ")
    peril.new_game(conn, db, party_id)
    assert [t["name"] for t in peril.view(conn, party_id)["teams"]] == ["Sharks FC", "Red", "Owls"]


def test_team_names_must_be_real_and_different(game):
    conn, db, party_id = game
    peril.new_game(conn, db, party_id)
    for bad in ("", "   ", "x" * (team_names.NAME_MAX + 1), "red"):
        with pytest.raises(ActionError):
            peril.rename_team(conn, party_id, 1, bad)
    peril.rename_team(conn, party_id, 2, "TEAM 2")   # its own name, new case: fine
    with pytest.raises(ActionError):
        peril.rename_team(conn, party_id, 9, "Ghosts")


def test_add_and_remove_teams_within_limits(game):
    conn, db, party_id = game
    peril.new_game(conn, db, party_id)
    with pytest.raises(ActionError):
        peril.remove_team(conn, party_id, 1)          # two is the minimum
    for _ in range(peril.game.MAX_TEAMS - 2):
        peril.add_team(conn, party_id)
    with pytest.raises(ActionError):
        peril.add_team(conn, party_id)                # six is the maximum
    peril.remove_team(conn, party_id, 2)
    teams = peril.view(conn, party_id)["teams"]
    assert [t["team"] for t in teams] == [1, 3, 4, 5, 6]   # the others keep their colors
    assert [t["name"] for t in teams] == ["Blue", "Green", "Purple", "Orange", "Pink"]
    peril.add_team(conn, party_id)                         # the free color comes back
    assert [t["name"] for t in peril.view(conn, party_id)["teams"]][:3] == ["Blue", "Red", "Green"]


def test_only_the_teams_people_picked_are_in_the_game(game):
    conn, db, party_id = game
    teams = lambda: [(t["team"], t["name"]) for t in peril.view(conn, party_id)["teams"]]
    peril.new_game(conn, db, party_id)
    peril.pick_teams(conn, party_id, [1, 3], drop_empty=True)
    assert teams() == [(1, "Blue"), (3, "Green")]                  # no empty Red between them
    peril.add_team(conn, party_id)                                 # the judge wants one more
    peril.rename_team(conn, party_id, 2, "Sharks")
    peril.pick_teams(conn, party_id, [1, 3], drop_empty=True)
    assert teams() == [(1, "Blue"), (2, "Sharks"), (3, "Green")]   # named on purpose: it stays
    peril.remove_team(conn, party_id, 2)
    peril.pick_teams(conn, party_id, [3], drop_empty=True)
    assert teams() == [(1, "Blue"), (3, "Green")]                  # never fewer than two
    peril.new_game(conn, db, party_id)
    assert teams() == [(1, "Blue"), (3, "Green")]                  # the next game keeps the colors
    peril.start(conn, party_id)
    with pytest.raises(ActionError):
        peril.pick_teams(conn, party_id, [4])


def test_a_game_with_a_gap_in_its_colors_plays_and_scores(game):
    conn, db, party_id = game
    peril.new_game(conn, db, party_id)
    peril.set_double_troubles(conn, party_id, False)
    peril.pick_teams(conn, party_id, [1, 3], drop_empty=True)
    peril.start(conn, party_id)
    peril.open_clue(conn, party_id, first_clue(conn, party_id)["id"])
    peril.open_buzzers(conn, party_id)
    assert peril.buzz(conn, party_id, 3)
    peril.judge(conn, party_id, True)
    view = peril.view(conn, party_id)
    assert {t["team"]: t["score"] for t in view["teams"]} == {1: 0, 3: view["clue"]["value"]} and view["next_team"] == 3


def test_a_color_name_already_taken_falls_back_to_a_number(game):
    conn, db, party_id = game
    peril.new_game(conn, db, party_id)
    peril.rename_team(conn, party_id, 1, "Green")
    peril.add_team(conn, party_id)                    # team 3 would be "Green"
    assert peril.view(conn, party_id)["teams"][-1]["name"] == "Team 7"


def test_teams_are_fixed_once_the_board_starts(game):
    conn, _, party_id = started(game)
    with pytest.raises(ActionError):
        peril.add_team(conn, party_id)
    with pytest.raises(ActionError):
        peril.remove_team(conn, party_id, 2)
    peril.rename_team(conn, party_id, 2, "Rockets")   # renaming still works
    assert peril.view(conn, party_id)["teams"][1]["name"] == "Rockets"


def test_three_teams_buzz_score_and_tie(game):
    conn, db, party_id = started(game, ("Sharks", "Jets", "Owls"))
    # Team 3 gets the $400 clue, team 1 the $800 one; team 2 is always too slow.
    for team, row in ((3, 1), (1, 3)):
        ready_clue(conn, party_id, first_clue(conn, party_id, row)["id"])
        with pytest.raises(ActionError):
            peril.buzz(conn, party_id, 4)             # no such team
        assert peril.buzz(conn, party_id, team) is True
        assert peril.buzz(conn, party_id, 2) is False
        peril.judge(conn, party_id, True)
        peril.back_to_board(conn, party_id)
    assert scores_by_team(conn, party_id) == {1: 800, 2: 0, 3: 400}

    peril.start_final(conn, db, party_id)
    peril.show_final_clue(conn, party_id)
    peril.reveal_final(conn, party_id)
    peril.score_final(conn, party_id, 1, 400, False)
    peril.score_final(conn, party_id, 2, 0, False)
    assert peril.view(conn, party_id)["status"] == "final"   # team 3 still to score
    peril.score_final(conn, party_id, 3, 0, True)
    view = peril.view(conn, party_id)
    assert view["status"] == "done" and view["winners"] == [1, 3]   # 400 each


def test_old_left_right_games_become_teams_1_and_2(tmp_path):
    """Migration 003 turns a two-side game into teams 1 and 2, keeping scores and the buzz."""
    import sqlite3 as raw
    from gamemaster import db as dbmod
    path = tmp_path / "old.db"
    conn = raw.connect(path, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    for file in sorted(dbmod.MIGRATIONS.glob("00[12]_*.sql")):
        for statement in dbmod._statements(file.read_text()):
            conn.execute(statement)
    conn.execute("PRAGMA user_version = 2")
    party_id = conn.execute("INSERT INTO party (room_code) VALUES ('ABCD')").lastrowid
    # Tables still have their names from before migration 008 (jeopardy_*).
    conn.execute("INSERT INTO jeopardy_game (id, party_id, status, left_name, right_name, clue_phase, buzzed_side)"
                 " VALUES (1, ?, 'board', 'Sharks', 'Jets', 'buzzed', 'right')", (party_id,))
    conn.execute("INSERT INTO jeopardy_score (game_id, side, delta) VALUES (1, 'left', 400), (1, 'right', -200)")
    conn.close()

    conn = connect(path)
    view = peril.view(conn, party_id)
    assert [(t["team"], t["name"], t["score"]) for t in view["teams"]] == [(1, "Sharks", 400), (2, "Jets", -200)]
    assert conn.execute("SELECT buzzed_team FROM peril_game").fetchone()[0] == 2


# Playing ---------------------------------------------------------------------


def started(game, names=("Sharks", "Jets"), double_troubles=False):
    """A started board with these teams (1, 2, 3... in order).

    Double Troubles are random, so they're taken off the board unless a test wants them.
    """
    conn, db, party_id = game
    peril.new_game(conn, db, party_id)
    if not double_troubles:
        conn.execute("UPDATE peril_clue SET double_trouble = 0")
    for number, name in enumerate(names, start=1):
        if number > peril.game.MIN_TEAMS:
            peril.add_team(conn, party_id)
        peril.rename_team(conn, party_id, number, name)
    peril.start(conn, party_id)
    return conn, db, party_id


def ready_clue(conn, party_id, clue_id):
    """The judge opens a square, reads it out and opens the buzzers (a Double Trouble waits for its wager)."""
    peril.open_clue(conn, party_id, clue_id)
    if peril.view(conn, party_id)["clue"]["phase"] == "reading":
        peril.open_buzzers(conn, party_id)


def scores_by_team(conn, party_id):
    return {t["team"]: t["score"] for t in peril.view(conn, party_id)["teams"]}


def test_first_buzz_wins_and_response_hidden_until_judged(game):
    conn, _, party_id = started(game)
    clue = first_clue(conn, party_id, 2)
    ready_clue(conn, party_id, clue["id"])
    view = peril.view(conn, party_id)
    assert view["clue"]["text"].endswith("clue 3") and view["clue"]["response"] is None
    with pytest.raises(ActionError):
        peril.judge(conn, party_id, True)   # nobody has buzzed
    assert peril.buzz(conn, party_id, 2) is True
    assert peril.buzz(conn, party_id, 1) is False
    assert peril.view(conn, party_id)["clue"]["buzzed"] == 2
    assert peril.view(conn, party_id)["clue"]["response"] is None
    peril.judge(conn, party_id, True)
    shown = peril.view(conn, party_id)["clue"]
    assert shown["response"].endswith("response 3") and shown["winner"] == 2
    assert scores_by_team(conn, party_id) == {1: 0, 2: 600}
    peril.back_to_board(conn, party_id)
    view = peril.view(conn, party_id)
    assert view["clue"] is None and view["categories"][0]["clues"][2]["done"]
    assert view["clues_left"] == 19 and view["next_team"] == 2


def test_nobody_can_buzz_until_the_judge_opens_the_buzzers(game):
    conn, _, party_id = started(game)
    peril.open_clue(conn, party_id, first_clue(conn, party_id)["id"])
    assert peril.view(conn, party_id)["clue"]["phase"] == "reading"
    assert peril.buzz(conn, party_id, 1) is False
    peril.open_buzzers(conn, party_id)
    assert peril.buzz(conn, party_id, 1) is True
    with pytest.raises(ActionError):
        peril.open_buzzers(conn, party_id)


def test_the_room_hears_a_clue_before_anyone_sees_it_and_the_judge_gets_the_answer_after(game):
    conn, _, party_id = started(game)
    peril.open_clue(conn, party_id, first_clue(conn, party_id)["id"])
    assert peril.view(conn, party_id)["clue"]["text"] is None
    card = peril.card(conn, party_id)
    assert card["text"] and card["response"] is None
    peril.open_buzzers(conn, party_id)
    assert peril.view(conn, party_id)["clue"]["text"] == card["text"]
    assert peril.card(conn, party_id)["response"]


def test_the_judge_can_give_more_time(game, monkeypatch):
    fake = FakeClock()
    monkeypatch.setattr(clock, "now", fake)
    conn, _, party_id = started(game)
    ready_clue(conn, party_id, first_clue(conn, party_id)["id"])
    fake.t += 60
    assert peril.buzz(conn, party_id, 1) is False
    peril.open_buzzers(conn, party_id)
    assert peril.buzz(conn, party_id, 1) is True


def test_a_score_can_be_fixed_by_hand_without_upsetting_undo_or_final_peril(game):
    conn, db, party_id = started(game)
    ready_clue(conn, party_id, first_clue(conn, party_id, 1)["id"])
    peril.buzz(conn, party_id, 1)
    peril.judge(conn, party_id, True)                          # Sharks 400
    peril.back_to_board(conn, party_id)
    peril.fix_score(conn, party_id, 2, 600)
    peril.fix_score(conn, party_id, 1, -100)
    assert points(conn, party_id) == [300, 600]
    peril.undo(conn, party_id)                                 # still the last clue, not the fix
    peril.undo(conn, party_id)
    assert points(conn, party_id) == [-100, 600]
    for bad in (0, None, 10 ** 9):
        with pytest.raises(ActionError):
            peril.fix_score(conn, party_id, 1, bad)
    peril.judge(conn, party_id, True)
    peril.back_to_board(conn, party_id)
    peril.start_final(conn, db, party_id)
    peril.show_final_clue(conn, party_id)
    peril.reveal_final(conn, party_id)
    assert peril.view(conn, party_id)["final"]["scored"] == []


def test_a_new_game_started_by_mistake_can_be_taken_back(game):
    conn, db, party_id = started(game)
    ready_clue(conn, party_id, first_clue(conn, party_id, 1)["id"])
    peril.buzz(conn, party_id, 1)
    peril.judge(conn, party_id, True)
    before = peril.view(conn, party_id)
    peril.new_game(conn, db, party_id)
    peril.undo(conn, party_id)
    assert peril.view(conn, party_id) == before


def test_wrong_answer_costs_the_value(game):
    conn, _, party_id = started(game)
    ready_clue(conn, party_id, first_clue(conn, party_id, 3)["id"])
    peril.buzz(conn, party_id, 1)
    peril.judge(conn, party_id, False)
    assert peril.scores(conn, peril.current_game(conn, party_id)["id"])[1] == -800


def test_a_played_clue_shows_who_won_it(game):
    conn, _, party_id = started(game)
    right, wrong, nobody = (first_clue(conn, party_id, row)["id"] for row in (0, 1, 2))
    ready_clue(conn, party_id, right)
    peril.buzz(conn, party_id, 2)
    peril.judge(conn, party_id, True)
    peril.back_to_board(conn, party_id)
    ready_clue(conn, party_id, wrong)
    peril.buzz(conn, party_id, 1)
    peril.judge(conn, party_id, False)
    peril.reveal(conn, party_id)                 # nobody stole it
    peril.back_to_board(conn, party_id)
    ready_clue(conn, party_id, nobody)
    peril.reveal(conn, party_id)
    peril.back_to_board(conn, party_id)
    played = {c["id"]: c for c in peril.view(conn, party_id)["categories"][0]["clues"]}
    assert played[right]["won_by"] == 2
    assert played[wrong]["won_by"] is None and played[nobody]["won_by"] is None
    assert first_clue(conn, party_id, 3)["won_by"] is None


def test_nobody_buzzes_no_points(game):
    conn, _, party_id = started(game)
    ready_clue(conn, party_id, first_clue(conn, party_id)["id"])
    with pytest.raises(ActionError):
        peril.back_to_board(conn, party_id)     # reveal first
    peril.reveal(conn, party_id)
    assert peril.buzz(conn, party_id, 1) is False   # too late
    peril.back_to_board(conn, party_id)
    view = peril.view(conn, party_id)
    assert view["clue"] is None and all(t["score"] == 0 for t in view["teams"])


def test_undo_a_buzz_reopens(game):
    conn, _, party_id = started(game)
    ready_clue(conn, party_id, first_clue(conn, party_id)["id"])
    peril.buzz(conn, party_id, 1)
    peril.undo(conn, party_id)
    assert peril.buzz(conn, party_id, 2) is True


def test_one_clue_at_a_time_and_no_replays(game):
    conn, _, party_id = started(game)
    clue = first_clue(conn, party_id)
    ready_clue(conn, party_id, clue["id"])
    with pytest.raises(ActionError):
        ready_clue(conn, party_id, first_clue(conn, party_id, 1)["id"])
    peril.reveal(conn, party_id)
    peril.back_to_board(conn, party_id)
    with pytest.raises(ActionError):
        ready_clue(conn, party_id, clue["id"])


def test_undo_steps_back_one_thing_at_a_time_and_says_what(game):
    conn, _, party_id = started(game)
    ready_clue(conn, party_id, first_clue(conn, party_id, 1)["id"])
    peril.buzz(conn, party_id, 1)
    peril.judge(conn, party_id, True)
    peril.back_to_board(conn, party_id)
    ready_clue(conn, party_id, first_clue(conn, party_id, 2)["id"])   # a second clue nobody gets
    peril.reveal(conn, party_id)
    peril.back_to_board(conn, party_id)

    seen = []
    while (view := peril.view(conn, party_id))["undo"]:
        clue = view["clue"]
        seen.append((clue and clue["phase"], view["undo"], view["teams"][0]["score"]))
        peril.undo(conn, party_id)
    assert seen == [
        (None, "back to the last clue", 400),
        ("revealed", "hide the answer", 400),
        ("open", "close the buzzers", 400),
        ("reading", "wrong square", 400),
        (None, "back to the last clue", 400),
        ("revealed", "Sharks wasn't right", 400),
        ("buzzed", "cancel the buzz", 0),
        ("open", "close the buzzers", 0),
        ("reading", "wrong square", 0),
        (None, "back to setup", 0),
    ]
    assert peril.view(conn, party_id)["clues_left"] == 20 and peril.view(conn, party_id)["status"] == "setup"


def test_undo_through_final_peril(game):
    conn, db, party_id = started(game)
    peril.start_final(conn, db, party_id)
    peril.show_final_clue(conn, party_id)
    peril.reveal_final(conn, party_id)
    peril.score_final(conn, party_id, 1, 0, True)
    words = []
    while peril.view(conn, party_id)["status"] == "final":
        words.append(peril.view(conn, party_id)["undo"])
        peril.undo(conn, party_id)
    assert words == ["Sharks's wager", "hide the answer", "hide the clue", "back to the board"]
    peril.start_final(conn, db, party_id)
    assert peril.view(conn, party_id)["final"]["phase"] == "category"


def test_final_peril_wagers_and_winner(game):
    conn, db, party_id = started(game)
    ready_clue(conn, party_id, first_clue(conn, party_id, 3)["id"])
    peril.buzz(conn, party_id, 1)
    peril.judge(conn, party_id, True)
    peril.back_to_board(conn, party_id)              # left 800, right 0

    peril.start_final(conn, db, party_id)
    view = peril.view(conn, party_id)
    assert view["status"] == "final" and view["final"]["text"] is None
    assert [t["max_wager"] for t in view["teams"]] == [800, 0]
    peril.show_final_clue(conn, party_id)
    assert peril.view(conn, party_id)["final"]["seconds_left"] == peril.game.FINAL_SECONDS
    assert peril.view(conn, party_id)["final"]["response"] is None
    peril.reveal_final(conn, party_id)

    with pytest.raises(ActionError):
        peril.score_final(conn, party_id, 1, 801, True)
    peril.score_final(conn, party_id, 1, 700, False)
    with pytest.raises(ActionError):
        peril.score_final(conn, party_id, 1, 100, True)   # once per team
    peril.score_final(conn, party_id, 2, 0, True)
    view = peril.view(conn, party_id)
    assert view["status"] == "done"
    assert [t["score"] for t in view["teams"]] == [100, 0]
    assert view["winners"] == [1]

    peril.undo(conn, party_id)                     # team 2's final entry comes back
    view = peril.view(conn, party_id)
    assert view["status"] == "final" and view["final"]["scored"] == [1]


def test_game_survives_a_restart(data_dir):
    conn = connect(data_dir / "gamemaster.db")
    db = clues.open_clues(data_dir)
    party_id = current_party(conn)["id"]
    peril.new_game(conn, db, party_id)
    peril.start(conn, party_id)
    ready_clue(conn, party_id, first_clue(conn, party_id)["id"])
    peril.buzz(conn, party_id, 2)
    conn.close()

    conn = connect(data_dir / "gamemaster.db")
    view = peril.view(conn, current_party(conn)["id"])
    assert view["clue"]["buzzed"] == 2


# Through the server ----------------------------------------------------------


def read_state(ws):
    while True:
        msg = ws.receive_json()
        if msg["type"] == "state":
            return msg["state"]


def test_pages_and_buzz_qr(data_dir):
    with TestClient(create_app(data_dir=data_dir, port=8765)) as client:
        assert client.get("/peril").status_code == 200
        assert client.get("/buzz").status_code == 200
        assert client.get("/qr.svg?to=buzz").status_code == 200
        assert client.get("/api/info").json()["buzz_url"].endswith("/buzz")
        assert client.get("/api/peril/clues").json() == {"ready": True}


def test_phone_buzz_over_websocket(data_dir):
    with TestClient(create_app(data_dir=data_dir, port=8765)) as client:
        post = lambda **body: client.post("/api/peril", json=body)
        assert post(action="new").status_code == 200
        assert post(action="rename_team", team=1, name="Sharks").status_code == 200
        assert post(action="add_team").status_code == 200
        assert post(action="start").status_code == 200
        with client.websocket_connect("/ws") as phone:
            state = read_state(phone)
            assert [t["name"] for t in state["peril"]["teams"]] == ["Sharks", "Red", "Green"]
            clue_id = state["peril"]["categories"][0]["clues"][0]["id"]
            assert post(action="open", clue_id=clue_id).status_code == 200
            assert read_state(phone)["peril"]["clue"]["phase"] == "reading"
            assert post(action="open_buzzers").status_code == 200
            assert read_state(phone)["peril"]["clue"]["phase"] == "open"
            phone.send_json({"type": "buzz", "team": 3})
            assert read_state(phone)["peril"]["clue"]["buzzed"] == 3
        assert client.get("/api/peril/card").json()["card"]["response"]
        res = post(action="reveal")
        assert res.status_code == 409 and "right or wrong" in res.json()["message"]
        assert post(action="nope").status_code == 400


def test_missing_clues_and_no_internet_gives_a_clear_message(tmp_path, monkeypatch):
    def offline(*_):
        raise OSError("no network")

    monkeypatch.setattr(clues.urllib.request, "urlretrieve", offline)
    with TestClient(create_app(data_dir=tmp_path, port=8765)) as client:
        assert client.get("/api/peril/clues").json() == {"ready": False}
        res = client.post("/api/peril", json={"action": "new"})
        assert res.status_code == 503 and "internet" in res.json()["message"]


# Timers ----------------------------------------------------------------------


class FakeClock:
    def __init__(self, start=1_000_000.0):
        self.t = start

    def __call__(self):
        return self.t


def test_the_buzz_window_starts_when_the_judge_opens_it(game, monkeypatch):
    fake = FakeClock()
    monkeypatch.setattr(clock, "now", fake)
    conn, _, party_id = started(game)
    peril.open_clue(conn, party_id, first_clue(conn, party_id)["id"])
    fake.t += 60                                          # a slow reader
    peril.open_buzzers(conn, party_id)
    assert peril.view(conn, party_id)["clue"]["buzz_left"] == peril.game.BUZZ_SECONDS

    fake.t += peril.game.BUZZ_SECONDS + peril.play.BUZZ_GRACE_SECONDS + 0.1
    assert peril.view(conn, party_id)["clue"]["buzz_left"] == 0
    assert peril.buzz(conn, party_id, 1) is False          # too late
    assert peril.buzz(conn, party_id, 1, by_judge=True)    # unless the judge says so


def test_a_buzz_just_after_the_window_still_counts(game, monkeypatch):
    fake = FakeClock()
    monkeypatch.setattr(clock, "now", fake)
    conn, _, party_id = started(game)
    ready_clue(conn, party_id, first_clue(conn, party_id)["id"])
    fake.t += peril.view(conn, party_id)["clue"]["buzz_seconds"] + peril.play.BUZZ_GRACE_SECONDS / 2
    assert peril.buzz(conn, party_id, 2) is True


def test_answer_clock_and_a_cancelled_buzz_gets_a_fresh_window(game, monkeypatch):
    fake = FakeClock()
    monkeypatch.setattr(clock, "now", fake)
    conn, _, party_id = started(game)
    ready_clue(conn, party_id, first_clue(conn, party_id)["id"])
    fake.t += 1
    peril.buzz(conn, party_id, 1)
    fake.t += 2
    clue = peril.view(conn, party_id)["clue"]
    assert clue["answer_left"] == peril.game.ANSWER_SECONDS - 2 and clue["buzz_left"] is None
    peril.undo(conn, party_id)
    assert peril.view(conn, party_id)["clue"]["buzz_left"] == pytest.approx(peril.game.BUZZ_SECONDS)


# Double Trouble ------------------------------------------------------------------


def double_troubles(conn, party_id):
    game_id = peril.current_game(conn, party_id)["id"]
    return conn.execute(
        "SELECT peril_clue.id, row, c.col FROM peril_clue JOIN peril_category c ON c.id = category_id"
        " WHERE c.game_id = ? AND double_trouble = 1 ORDER BY c.col",
        (game_id,),
    ).fetchall()


def test_two_double_troubles_in_different_columns_never_in_the_top_row(game):
    conn, db, party_id = game
    peril.new_game(conn, db, party_id)
    dds = double_troubles(conn, party_id)
    assert len(dds) == peril.board.DOUBLE_TROUBLES
    assert len({d["col"] for d in dds}) == len(dds)
    assert all(d["row"] >= 2 for d in dds)
    assert "double_trouble" not in str(peril.view(conn, party_id)["categories"])   # no spoilers


def test_swapping_a_category_keeps_its_double_trouble_square(game):
    conn, db, party_id = game
    peril.new_game(conn, db, party_id)
    before = double_troubles(conn, party_id)
    peril.reroll(conn, db, party_id, before[0]["col"])
    after = double_troubles(conn, party_id)
    assert [(d["col"], d["row"]) for d in after] == [(d["col"], d["row"]) for d in before]


def test_double_trouble_wager_then_clue_then_score_the_wager(game, monkeypatch):
    monkeypatch.setattr(clock, "now", FakeClock())
    conn, _, party_id = started(game, ("Sharks", "Jets", "Owls"), double_troubles=True)
    # Team 3 gets a normal clue right first, so it's the suggested team.
    normal = next(c for c in peril.view(conn, party_id)["categories"][0]["clues"]
                  if c["id"] not in {d["id"] for d in double_troubles(conn, party_id)})
    ready_clue(conn, party_id, normal["id"])
    peril.buzz(conn, party_id, 3)
    peril.judge(conn, party_id, True)
    peril.back_to_board(conn, party_id)
    owls = scores_by_team(conn, party_id)[3]

    dd = double_troubles(conn, party_id)[0]
    ready_clue(conn, party_id, dd["id"])
    clue = peril.view(conn, party_id)["clue"]
    assert clue["phase"] == "wager" and clue["double_trouble"] and clue["text"] is None
    assert clue["suggested_team"] == 3
    assert {w["team"]: w["max"] for w in clue["wager_limits"]} == {1: 1000, 2: 1000, 3: max(owls, 1000)}
    assert peril.buzz(conn, party_id, 1) is False                 # no buzzers on a Double Trouble
    with pytest.raises(ActionError):
        peril.reveal(conn, party_id)                              # wager first
    for bad in (0, 4, 1001):
        with pytest.raises(ActionError):
            peril.double_trouble_wager(conn, party_id, 1, bad)

    peril.double_trouble_wager(conn, party_id, 1, 1000)
    clue = peril.view(conn, party_id)["clue"]
    assert clue["phase"] == "reading" and clue["buzzed"] == 1 and clue["text"] is None and clue["wager"] == 1000
    with pytest.raises(ActionError):
        peril.judge(conn, party_id, True)                         # nobody has heard it yet
    peril.open_buzzers(conn, party_id)                            # read out: its team's clock starts
    clue = peril.view(conn, party_id)["clue"]
    assert clue["phase"] == "buzzed" and clue["text"]
    assert clue["answer_left"] == pytest.approx(peril.game.ANSWER_SECONDS, abs=0.5)
    peril.undo(conn, party_id)
    assert peril.view(conn, party_id)["clue"]["phase"] == "reading"
    peril.undo(conn, party_id)                              # oops, wrong team
    assert peril.view(conn, party_id)["clue"]["phase"] == "wager"
    peril.double_trouble_wager(conn, party_id, 2, 700)
    peril.open_buzzers(conn, party_id)
    peril.judge(conn, party_id, False)
    peril.back_to_board(conn, party_id)
    assert scores_by_team(conn, party_id)[2] == -700

    peril.undo(conn, party_id)                                    # comes back worth the wager
    clue = peril.view(conn, party_id)["clue"]
    assert clue["phase"] == "revealed" and clue["wager"] == 700
    peril.undo(conn, party_id)                                    # Jets weren't wrong
    peril.judge(conn, party_id, True)
    assert scores_by_team(conn, party_id)[2] == 700


def test_daily_double_migration_keeps_boards(data_dir):
    conn = connect(data_dir / "gamemaster.db")
    assert conn.execute("PRAGMA user_version").fetchone()[0] >= 5
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


# Steals --------------------------------------------------------------------------


def buzzed_clue(game, team=1):
    conn, _, party_id = started(game)
    ready_clue(conn, party_id, first_clue(conn, party_id, 1)["id"])   # $400
    peril.buzz(conn, party_id, team)
    return conn, party_id


def points(conn, party_id):
    return [t["score"] for t in peril.view(conn, party_id)["teams"]]


def test_a_wrong_answer_opens_a_steal_for_the_other_team(game):
    conn, party_id = buzzed_clue(game)
    peril.judge(conn, party_id, False)
    clue = peril.view(conn, party_id)["clue"]
    assert clue["phase"] == "open" and clue["missed"] == [1] and clue["response"] is None
    assert clue["buzz_left"] == pytest.approx(peril.game.BUZZ_SECONDS, abs=0.5)
    assert peril.buzz(conn, party_id, 1) is False              # one answer each
    assert peril.buzz(conn, party_id, 1, by_judge=True) is False
    assert peril.buzz(conn, party_id, 2) is True
    peril.judge(conn, party_id, True)
    assert points(conn, party_id) == [-400, 400]


def test_once_every_team_has_missed_the_response_goes_up(game):
    conn, party_id = buzzed_clue(game)
    peril.judge(conn, party_id, False)
    peril.buzz(conn, party_id, 2)
    peril.judge(conn, party_id, False)
    clue = peril.view(conn, party_id)["clue"]
    assert clue["phase"] == "revealed" and clue["winner"] is None and clue["response"]
    peril.back_to_board(conn, party_id)
    assert points(conn, party_id) == [-400, -400]


def test_undo_during_a_steal_takes_back_the_miss(game):
    conn, party_id = buzzed_clue(game)
    peril.judge(conn, party_id, False)
    peril.reveal(conn, party_id)                               # nobody stole it
    peril.undo(conn, party_id)                                 # hides the answer again
    assert peril.view(conn, party_id)["clue"]["phase"] == "open"
    peril.undo(conn, party_id)
    clue = peril.view(conn, party_id)["clue"]
    assert clue["phase"] == "buzzed" and clue["buzzed"] == 1 and clue["missed"] == []
    assert points(conn, party_id) == [0, 0]


def test_no_steal_on_a_double_trouble(game):
    conn, _, party_id = started(game)
    clue_id = first_clue(conn, party_id)["id"]
    conn.execute("UPDATE peril_clue SET double_trouble = 1 WHERE id = ?", (clue_id,))
    peril.open_clue(conn, party_id, clue_id)
    assert peril.card(conn, party_id) is None                  # hidden until the wager is in
    peril.double_trouble_wager(conn, party_id, 1, 500)
    assert peril.card(conn, party_id)["text"]
    peril.open_buzzers(conn, party_id)
    assert peril.card(conn, party_id)["response"]
    peril.judge(conn, party_id, False)
    assert peril.view(conn, party_id)["clue"]["phase"] == "revealed"
    assert points(conn, party_id) == [-500, 0]


# The judge's phone ------------------------------------------------------------------


def test_the_judges_page_follows_the_tv_and_the_tv_knows_the_judge_is_there(data_dir):
    with TestClient(create_app(data_dir=data_dir, port=8765)) as client:
        assert client.get("/judge").status_code == 200
        assert client.get("/card").url.path == "/judge"        # the old address still works
        with client.websocket_connect("/ws") as phone:
            assert read_state(phone)["on_tv"] is None
            client.get("/survey")
            assert read_state(phone)["on_tv"] == "survey"
            client.get("/peril")
            assert read_state(phone)["on_tv"] == "peril"
            phone.send_json({"type": "judge"})
            while (msg := phone.receive_json())["type"] != "phones" or not msg["judges"]:
                pass
            assert msg["judges"] == 1

# Clues that need a picture, a clip or a sound -------------------------------------


@pytest.mark.parametrize("text", [
    "It's the garment being worn here",
    "Named for this faraway city [Listen.]",
    "Take a look at this then-young man from Wyoming",
    "Seen on the right, this Stooge had a bowl cut",
])
def test_clues_that_point_at_the_shows_screen_are_spotted(text):
    assert clues.MEDIA_CLUE.search(text)


def test_a_clue_file_saved_before_the_filter_is_cleaned_when_opened(data_dir):
    with sqlite3.connect(clues.db_path(data_dir)) as db:
        db.execute("UPDATE clue SET text = 'The dance being performed here' WHERE row = 3 AND category_id ="
                   " (SELECT id FROM category WHERE name = 'SINGLE 4')")
    opened = clues.open_clues(data_dir)
    names = {r["name"] for r in opened.execute("SELECT name FROM category")}
    assert "SINGLE 4" not in names and "SINGLE 5" in names
    assert opened.execute("SELECT COUNT(*) FROM clue").fetchone()[0] == len(names) * 5


def test_boards_draw_the_approved_categories_first(data_dir):
    (data_dir / clues.APPROVED_FILE).write_text("# read through\n" + "".join(
        f"2020-01-{n + 1:02d}|1|SINGLE {n}\n" for n in range(5)) + "2021-02-03|3|FINAL 2\n")
    conn, db = connect(data_dir / "gamemaster.db"), clues.open_clues(data_dir)
    party_id = current_party(conn)["id"]
    names = lambda: {c["name"] for c in peril.view(conn, party_id)["categories"]}
    peril.new_game(conn, db, party_id, "easier")
    assert names() == {f"SINGLE {n}" for n in range(5)}
    peril.start(conn, party_id)
    peril.start_final(conn, db, party_id)
    assert peril.view(conn, party_id)["final"]["category"] == "FINAL 2"
    peril.new_game(conn, db, party_id, "easier")               # all used: on to the rest
    assert not names() & {f"SINGLE {n}" for n in range(5)}


def test_the_judge_can_skip_a_dud_clue_before_the_buzzers_open(game):
    conn, _, party_id = started(game)
    peril.open_clue(conn, party_id, first_clue(conn, party_id)["id"])
    peril.skip(conn, party_id)
    view = peril.view(conn, party_id)
    assert view["clue"] is None and view["clues_left"] == 19 and points(conn, party_id) == [0, 0]
    ready_clue(conn, party_id, first_clue(conn, party_id, 1)["id"])
    with pytest.raises(ActionError):
        peril.skip(conn, party_id)


def test_a_skipped_double_trouble_can_come_back_with_undo(game):
    conn, _, party_id = started(game)
    clue_id = first_clue(conn, party_id)["id"]
    conn.execute("UPDATE peril_clue SET double_trouble = 1 WHERE id = ?", (clue_id,))
    peril.open_clue(conn, party_id, clue_id)
    peril.double_trouble_wager(conn, party_id, 1, 500)
    peril.skip(conn, party_id)
    assert points(conn, party_id) == [0, 0]
    peril.undo(conn, party_id)
    assert peril.view(conn, party_id)["clue"]["phase"] == "wager"


def test_a_judges_phone_that_went_quiet_stops_counting(data_dir, monkeypatch):
    from gamemaster import live
    monkeypatch.setattr(live, "SWEEP_SECONDS", 0.05)
    monkeypatch.setattr(live, "QUIET_SECONDS", 0.3)
    with TestClient(create_app(data_dir=data_dir, port=8765)) as client:
        with client.websocket_connect("/ws") as tv, client.websocket_connect("/ws") as phone:
            phone.send_json({"type": "judge"})
            seen = []
            while seen[-2:] != [1, 0]:                         # there, then asleep with its connection still open
                msg = tv.receive_json()
                if msg["type"] == "phones" and (not seen or seen[-1] != msg["judges"]):
                    seen.append(msg["judges"])
            phone.send_json({"type": "ping"})                  # awake again
            while (msg := tv.receive_json())["type"] != "phones" or not msg["judges"]:
                pass


def test_easier_boards_use_the_easy_list_and_swaps_stay_easy(data_dir):
    import yaml
    easy = [{"key": f"easy|{n}", "name": f"EASY {n}", "note": "", "clues": [[f"Easy {n}.{i}", "yes"] for i in range(5)]}
            for n in range(8)]
    (data_dir / clues.EASY_FILE).write_text(yaml.safe_dump({"categories": easy, "finals": ["2021-02-02|3|FINAL 1"]}))
    clues.open_clues(data_dir).close()
    conn, db = connect(data_dir / "gamemaster.db"), clues.open_clues(data_dir)   # opened twice: no doubles
    assert db.execute("SELECT COUNT(*) FROM category WHERE name LIKE 'EASY%'").fetchone()[0] == 8
    party_id = current_party(conn)["id"]
    names = lambda: [c["name"] for c in peril.view(conn, party_id)["categories"]]
    peril.new_game(conn, db, party_id)                                           # easier is the default
    assert all(n.startswith("EASY") for n in names())
    peril.reroll(conn, db, party_id, 0)
    assert all(n.startswith("EASY") for n in names())
    peril.start(conn, party_id)
    peril.start_final(conn, db, party_id)
    assert peril.view(conn, party_id)["final"]["category"] == "FINAL 1"
    peril.new_game(conn, db, party_id, "mixed")
    assert len([n for n in names() if n.startswith("EASY")]) <= 3


def test_the_easy_list_sets_the_order_of_clues_already_in_the_file(data_dir):
    import yaml
    db = clues.open_clues(data_dir)
    known = db.execute("SELECT * FROM category LIMIT 1").fetchone()
    db.close()
    ordered = [[f"Clue {n}", f"Answer {n}"] for n in (3, 1, 5, 4, 2)]
    easy = [{"key": known["key"], "name": known["name"], "note": "", "clues": ordered}]
    (data_dir / clues.EASY_FILE).write_text(yaml.safe_dump({"categories": easy}))
    clues.open_clues(data_dir).close()
    db = clues.open_clues(data_dir)                                              # opened twice: no doubles
    rows = db.execute("SELECT text, response FROM clue WHERE category_id = ? ORDER BY row", (known["id"],))
    assert [list(r) for r in rows] == ordered


def test_categories_full_of_old_dates_come_last(data_dir):
    with sqlite3.connect(clues.db_path(data_dir)) as db:
        db.execute("UPDATE clue SET text = 'In 1883 this happened' WHERE row <= 2 AND category_id IN"
                   " (SELECT id FROM category WHERE name IN ('SINGLE 1', 'SINGLE 2'))")
    names = [r["name"] for r in clues.shuffled(clues.open_clues(data_dir), "category", "single")]
    assert set(names[-2:]) == {"SINGLE 1", "SINGLE 2"}


def test_the_judge_says_who_goes_first_then_right_answers_take_over(game):
    conn, _, party_id = started(game, ("Sharks", "Jets", "Owls"))
    next_team = lambda: peril.view(conn, party_id)["next_team"]
    assert next_team() is None
    peril.set_picker(conn, party_id, 3)
    assert next_team() == 3
    clue_id = first_clue(conn, party_id)["id"]
    conn.execute("UPDATE peril_clue SET double_trouble = 1 WHERE id = ?", (clue_id,))
    peril.open_clue(conn, party_id, clue_id)
    assert peril.view(conn, party_id)["clue"]["suggested_team"] == 3   # nobody has to say it again
    peril.undo(conn, party_id)

    ready_clue(conn, party_id, first_clue(conn, party_id, 1)["id"])
    peril.buzz(conn, party_id, 1)
    peril.judge(conn, party_id, True)
    assert next_team() == 1
    peril.undo(conn, party_id)
    assert next_team() == 3                                            # as it was
    peril.judge(conn, party_id, True)
    peril.back_to_board(conn, party_id)
    peril.set_picker(conn, party_id, 2)                                # the judge changes it
    assert next_team() == 2


def test_a_new_game_keeps_the_team_names_or_starts_them_over(game):
    conn, db, party_id = started(game, ("Sharks", "Jets", "Owls"))
    names = lambda: [t["name"] for t in peril.view(conn, party_id)["teams"]]
    peril.new_game(conn, db, party_id, "harder")
    assert names() == ["Sharks", "Jets", "Owls"]
    peril.new_game(conn, db, party_id, "harder", fresh_names=True)
    assert names() == ["Blue", "Red", "Green"]


def test_double_troubles_can_be_turned_off_and_stay_off(game):
    conn, db, party_id = game
    peril.new_game(conn, db, party_id, "harder")
    assert len(double_troubles(conn, party_id)) == 2
    peril.set_double_troubles(conn, party_id, False)
    assert not double_troubles(conn, party_id)
    peril.new_game(conn, db, party_id, "harder")
    assert not double_troubles(conn, party_id) and not peril.view(conn, party_id)["double_troubles"]
    peril.set_double_troubles(conn, party_id, True)
    assert len(double_troubles(conn, party_id)) == 2


def test_the_game_can_end_without_final_peril_and_go_on_again(game):
    conn, db, party_id = started(game)
    ready_clue(conn, party_id, first_clue(conn, party_id, 1)["id"])
    with pytest.raises(ActionError):
        peril.finish(conn, party_id)                           # a clue is up
    peril.buzz(conn, party_id, 2)
    peril.judge(conn, party_id, True)
    peril.back_to_board(conn, party_id)
    peril.finish(conn, party_id)
    view = peril.view(conn, party_id)
    assert view["status"] == "done" and view["winners"] == [2]
    peril.undo(conn, party_id)
    assert peril.view(conn, party_id)["status"] == "board"

    peril.start_final(conn, db, party_id)
    peril.show_final_clue(conn, party_id)
    peril.reveal_final(conn, party_id)
    peril.score_final(conn, party_id, 1, 0, True)
    peril.finish(conn, party_id)                               # given up halfway
    peril.undo(conn, party_id)
    view = peril.view(conn, party_id)
    assert view["status"] == "final" and view["final"]["scored"] == [1]
