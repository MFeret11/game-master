"""Jeopardy: the clue import, the game rules, and the buzzers (SPEC §6).

Uses a small made-up clue file in the dataset's format, never real clues.
"""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from gamemaster import clues, jeopardy
from gamemaster.app import create_app
from gamemaster.db import connect
from gamemaster.party import ActionError, current_party

HEADER = "round\tclue_value\tdaily_double_value\tcategory\tcomments\tanswer\tquestion\tair_date\tnotes\n"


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
    view = jeopardy.view(conn, party_id)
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


def test_mixed_board_has_three_of_each_and_board_values(game):
    conn, db, party_id = game
    jeopardy.new_game(conn, db, party_id)
    view = jeopardy.view(conn, party_id)
    names = [c["name"] for c in view["categories"]]
    assert len(names) == 6
    assert sum(n.startswith("DOUBLE") for n in names) == 3
    assert all([c["value"] for c in cat["clues"]] == [200, 400, 600, 800, 1000] for cat in view["categories"])


def test_setup_never_sends_clue_text(game):
    conn, db, party_id = game
    jeopardy.new_game(conn, db, party_id)
    view = jeopardy.view(conn, party_id)
    assert "clue 1" not in str(view)
    assert view["clue"] is None


def test_reroll_swaps_one_category_for_a_new_one_of_the_same_level(game):
    conn, db, party_id = game
    jeopardy.new_game(conn, db, party_id, "harder")
    before = [c["name"] for c in jeopardy.view(conn, party_id)["categories"]]
    jeopardy.reroll(conn, db, party_id, 2)
    after = [c["name"] for c in jeopardy.view(conn, party_id)["categories"]]
    assert after[2] != before[2] and after[2].startswith("DOUBLE")
    assert after[:2] == before[:2] and after[3:] == before[3:]
    assert len(set(after)) == 6


def test_categories_never_repeat_across_boards(game):
    conn, db, party_id = game
    seen = []
    for _ in range(2):
        jeopardy.new_game(conn, db, party_id, "easier")
        seen += [c["name"] for c in jeopardy.view(conn, party_id)["categories"]]
    assert len(seen) == len(set(seen)) == 12
    with pytest.raises(ActionError):  # only 13 single categories exist
        jeopardy.new_game(conn, db, party_id, "easier")


# Teams -----------------------------------------------------------------------


def test_new_board_starts_with_two_teams_and_keeps_names(game):
    conn, db, party_id = game
    jeopardy.new_game(conn, db, party_id)
    assert [t["name"] for t in jeopardy.view(conn, party_id)["teams"]] == ["Blue", "Red"]
    jeopardy.add_team(conn, party_id, "Owls")
    jeopardy.rename_team(conn, party_id, 1, "  Sharks   FC ")
    jeopardy.new_game(conn, db, party_id)
    assert [t["name"] for t in jeopardy.view(conn, party_id)["teams"]] == ["Sharks FC", "Red", "Owls"]


def test_team_names_must_be_real_and_different(game):
    conn, db, party_id = game
    jeopardy.new_game(conn, db, party_id)
    for bad in ("", "   ", "x" * (jeopardy.NAME_MAX + 1), "red"):
        with pytest.raises(ActionError):
            jeopardy.rename_team(conn, party_id, 1, bad)
    jeopardy.rename_team(conn, party_id, 2, "TEAM 2")   # its own name, new case: fine
    with pytest.raises(ActionError):
        jeopardy.rename_team(conn, party_id, 9, "Ghosts")


def test_add_and_remove_teams_within_limits(game):
    conn, db, party_id = game
    jeopardy.new_game(conn, db, party_id)
    with pytest.raises(ActionError):
        jeopardy.remove_team(conn, party_id, 1)          # two is the minimum
    for _ in range(jeopardy.MAX_TEAMS - 2):
        jeopardy.add_team(conn, party_id)
    with pytest.raises(ActionError):
        jeopardy.add_team(conn, party_id)                # six is the maximum
    jeopardy.remove_team(conn, party_id, 2)
    teams = jeopardy.view(conn, party_id)["teams"]
    assert [t["team"] for t in teams] == [1, 2, 3, 4, 5]   # later teams move up
    # Teams named after their color take the color of their new number.
    assert [t["name"] for t in teams] == ["Blue", "Red", "Green", "Purple", "Orange"]
    jeopardy.add_team(conn, party_id)
    assert jeopardy.view(conn, party_id)["teams"][-1]["name"] == "Pink"


def test_a_renamed_team_keeps_its_name_when_teams_move_up(game):
    conn, db, party_id = game
    jeopardy.new_game(conn, db, party_id)
    jeopardy.add_team(conn, party_id)
    jeopardy.rename_team(conn, party_id, 3, "Sharks")
    jeopardy.remove_team(conn, party_id, 1)
    assert [t["name"] for t in jeopardy.view(conn, party_id)["teams"]] == ["Blue", "Sharks"]


def test_a_color_name_already_taken_falls_back_to_a_number(game):
    conn, db, party_id = game
    jeopardy.new_game(conn, db, party_id)
    jeopardy.rename_team(conn, party_id, 1, "Green")
    jeopardy.add_team(conn, party_id)                    # team 3 would be "Green"
    assert jeopardy.view(conn, party_id)["teams"][-1]["name"] == "Team 7"


def test_teams_are_fixed_once_the_board_starts(game):
    conn, _, party_id = started(game)
    with pytest.raises(ActionError):
        jeopardy.add_team(conn, party_id)
    with pytest.raises(ActionError):
        jeopardy.remove_team(conn, party_id, 2)
    jeopardy.rename_team(conn, party_id, 2, "Rockets")   # renaming still works
    assert jeopardy.view(conn, party_id)["teams"][1]["name"] == "Rockets"


def test_three_teams_buzz_score_and_tie(game):
    conn, db, party_id = started(game, ("Sharks", "Jets", "Owls"))
    # Team 3 gets the $400 clue, team 1 the $800 one; team 2 is always too slow.
    for team, row in ((3, 1), (1, 3)):
        jeopardy.open_clue(conn, party_id, first_clue(conn, party_id, row)["id"])
        with pytest.raises(ActionError):
            jeopardy.buzz(conn, party_id, 4)             # no such team
        assert jeopardy.buzz(conn, party_id, team) is True
        assert jeopardy.buzz(conn, party_id, 2) is False
        jeopardy.reveal(conn, party_id)
        jeopardy.judge(conn, party_id, True)
    assert scores_by_team(conn, party_id) == {1: 800, 2: 0, 3: 400}

    jeopardy.start_final(conn, db, party_id)
    jeopardy.show_final_clue(conn, party_id)
    jeopardy.reveal_final(conn, party_id)
    jeopardy.score_final(conn, party_id, 1, 400, False)
    jeopardy.score_final(conn, party_id, 2, 0, False)
    assert jeopardy.view(conn, party_id)["status"] == "final"   # team 3 still to score
    jeopardy.score_final(conn, party_id, 3, 0, True)
    view = jeopardy.view(conn, party_id)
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
    conn.execute("INSERT INTO jeopardy_game (id, party_id, status, left_name, right_name, clue_phase, buzzed_side)"
                 " VALUES (1, ?, 'board', 'Sharks', 'Jets', 'buzzed', 'right')", (party_id,))
    conn.execute("INSERT INTO jeopardy_score (game_id, side, delta) VALUES (1, 'left', 400), (1, 'right', -200)")
    conn.close()

    conn = connect(path)
    view = jeopardy.view(conn, party_id)
    assert [(t["team"], t["name"], t["score"]) for t in view["teams"]] == [(1, "Sharks", 400), (2, "Jets", -200)]
    assert conn.execute("SELECT buzzed_team FROM jeopardy_game").fetchone()[0] == 2


# Playing ---------------------------------------------------------------------


def started(game, names=("Sharks", "Jets"), daily_doubles=False):
    """A started board with these teams (1, 2, 3... in order).

    Daily Doubles are random, so they're taken off the board unless a test wants them.
    """
    conn, db, party_id = game
    jeopardy.new_game(conn, db, party_id)
    if not daily_doubles:
        conn.execute("UPDATE jeopardy_clue SET daily_double = 0")
    for number, name in enumerate(names, start=1):
        if number > jeopardy.MIN_TEAMS:
            jeopardy.add_team(conn, party_id)
        jeopardy.rename_team(conn, party_id, number, name)
    jeopardy.start(conn, party_id)
    return conn, db, party_id


def scores_by_team(conn, party_id):
    return {t["team"]: t["score"] for t in jeopardy.view(conn, party_id)["teams"]}


def test_first_buzz_wins_and_response_hidden_until_reveal(game):
    conn, _, party_id = started(game)
    clue = first_clue(conn, party_id, 2)
    jeopardy.open_clue(conn, party_id, clue["id"])
    view = jeopardy.view(conn, party_id)
    assert view["clue"]["text"].endswith("clue 3") and view["clue"]["response"] is None
    assert jeopardy.buzz(conn, party_id, 2) is True
    assert jeopardy.buzz(conn, party_id, 1) is False
    assert jeopardy.view(conn, party_id)["clue"]["buzzed"] == 2
    with pytest.raises(ActionError):
        jeopardy.judge(conn, party_id, True)   # must reveal first
    jeopardy.reveal(conn, party_id)
    assert jeopardy.view(conn, party_id)["clue"]["response"].endswith("response 3")
    jeopardy.judge(conn, party_id, True)
    view = jeopardy.view(conn, party_id)
    assert scores_by_team(conn, party_id) == {1: 0, 2: 600}
    assert view["clue"] is None and view["categories"][0]["clues"][2]["done"]
    assert view["clues_left"] == 29


def test_wrong_answer_costs_the_value(game):
    conn, _, party_id = started(game)
    jeopardy.open_clue(conn, party_id, first_clue(conn, party_id, 4)["id"])
    jeopardy.buzz(conn, party_id, 1)
    jeopardy.reveal(conn, party_id)
    jeopardy.judge(conn, party_id, False)
    assert jeopardy.scores(conn, jeopardy.current_game(conn, party_id)["id"])[1] == -1000


def test_nobody_buzzes_no_points(game):
    conn, _, party_id = started(game)
    jeopardy.open_clue(conn, party_id, first_clue(conn, party_id)["id"])
    with pytest.raises(ActionError):
        jeopardy.no_points(conn, party_id)     # reveal first
    jeopardy.reveal(conn, party_id)
    assert jeopardy.buzz(conn, party_id, 1) is False   # too late
    jeopardy.no_points(conn, party_id)
    view = jeopardy.view(conn, party_id)
    assert view["clue"] is None and all(t["score"] == 0 for t in view["teams"])


def test_cancel_buzz_reopens(game):
    conn, _, party_id = started(game)
    jeopardy.open_clue(conn, party_id, first_clue(conn, party_id)["id"])
    jeopardy.buzz(conn, party_id, 1)
    jeopardy.clear_buzz(conn, party_id)
    assert jeopardy.buzz(conn, party_id, 2) is True


def test_one_clue_at_a_time_and_no_replays(game):
    conn, _, party_id = started(game)
    clue = first_clue(conn, party_id)
    jeopardy.open_clue(conn, party_id, clue["id"])
    with pytest.raises(ActionError):
        jeopardy.open_clue(conn, party_id, first_clue(conn, party_id, 1)["id"])
    jeopardy.reveal(conn, party_id)
    jeopardy.no_points(conn, party_id)
    with pytest.raises(ActionError):
        jeopardy.open_clue(conn, party_id, clue["id"])


def test_undo_brings_the_clue_back_to_be_marked_again(game):
    conn, _, party_id = started(game)
    jeopardy.open_clue(conn, party_id, first_clue(conn, party_id, 1)["id"])
    jeopardy.buzz(conn, party_id, 1)
    jeopardy.reveal(conn, party_id)
    jeopardy.judge(conn, party_id, False)
    jeopardy.undo(conn, party_id)
    view = jeopardy.view(conn, party_id)
    assert view["teams"][0]["score"] == 0
    assert view["clue"]["phase"] == "revealed" and view["clue"]["buzzed"] == 1
    jeopardy.judge(conn, party_id, True)
    assert jeopardy.view(conn, party_id)["teams"][0]["score"] == 400


def test_final_jeopardy_wagers_and_winner(game):
    conn, db, party_id = started(game)
    jeopardy.open_clue(conn, party_id, first_clue(conn, party_id, 4)["id"])
    jeopardy.buzz(conn, party_id, 1)
    jeopardy.reveal(conn, party_id)
    jeopardy.judge(conn, party_id, True)              # left 1000, right 0

    jeopardy.start_final(conn, db, party_id)
    view = jeopardy.view(conn, party_id)
    assert view["status"] == "final" and view["final"]["text"] is None
    assert [t["max_wager"] for t in view["teams"]] == [1000, 0]
    jeopardy.show_final_clue(conn, party_id)
    assert jeopardy.view(conn, party_id)["final"]["seconds_left"] == jeopardy.FINAL_SECONDS
    assert jeopardy.view(conn, party_id)["final"]["response"] is None
    jeopardy.reveal_final(conn, party_id)

    with pytest.raises(ActionError):
        jeopardy.score_final(conn, party_id, 1, 1001, True)
    jeopardy.score_final(conn, party_id, 1, 700, False)
    with pytest.raises(ActionError):
        jeopardy.score_final(conn, party_id, 1, 100, True)   # once per team
    jeopardy.score_final(conn, party_id, 2, 0, True)
    view = jeopardy.view(conn, party_id)
    assert view["status"] == "done"
    assert [t["score"] for t in view["teams"]] == [300, 0]
    assert view["winners"] == [1]

    jeopardy.undo(conn, party_id)                     # team 2's final entry comes back
    view = jeopardy.view(conn, party_id)
    assert view["status"] == "final" and view["final"]["scored"] == [1]


def test_game_survives_a_restart(data_dir):
    conn = connect(data_dir / "gamemaster.db")
    db = clues.open_clues(data_dir)
    party_id = current_party(conn)["id"]
    jeopardy.new_game(conn, db, party_id)
    jeopardy.start(conn, party_id)
    jeopardy.open_clue(conn, party_id, first_clue(conn, party_id)["id"])
    jeopardy.buzz(conn, party_id, 2)
    conn.close()

    conn = connect(data_dir / "gamemaster.db")
    view = jeopardy.view(conn, current_party(conn)["id"])
    assert view["clue"]["buzzed"] == 2


# Through the server ----------------------------------------------------------


def read_state(ws):
    while True:
        msg = ws.receive_json()
        if msg["type"] == "state":
            return msg["state"]


def test_pages_and_buzz_qr(data_dir):
    with TestClient(create_app(data_dir=data_dir, port=8765)) as client:
        assert client.get("/jeopardy").status_code == 200
        assert client.get("/buzz").status_code == 200
        assert client.get("/qr.svg?to=buzz").status_code == 200
        assert client.get("/api/info").json()["buzz_url"].endswith("/buzz")
        assert client.get("/api/jeopardy/clues").json() == {"ready": True}


def test_phone_buzz_over_websocket(data_dir):
    with TestClient(create_app(data_dir=data_dir, port=8765)) as client:
        post = lambda **body: client.post("/api/jeopardy", json=body)
        assert post(action="new").status_code == 200
        assert post(action="rename_team", team=1, name="Sharks").status_code == 200
        assert post(action="add_team").status_code == 200
        assert post(action="start").status_code == 200
        with client.websocket_connect("/ws") as phone:
            state = read_state(phone)
            assert [t["name"] for t in state["jeopardy"]["teams"]] == ["Sharks", "Red", "Green"]
            clue_id = state["jeopardy"]["categories"][0]["clues"][0]["id"]
            assert post(action="open", clue_id=clue_id).status_code == 200
            assert read_state(phone)["jeopardy"]["clue"]["phase"] == "open"
            phone.send_json({"type": "buzz", "team": 3})
            assert read_state(phone)["jeopardy"]["clue"]["buzzed"] == 3
        res = post(action="judge", right=True)
        assert res.status_code == 409 and "Reveal" in res.json()["message"]
        assert post(action="nope").status_code == 400


def test_missing_clues_and_no_internet_gives_a_clear_message(tmp_path, monkeypatch):
    def offline(*_):
        raise OSError("no network")

    monkeypatch.setattr(clues.urllib.request, "urlretrieve", offline)
    with TestClient(create_app(data_dir=tmp_path, port=8765)) as client:
        assert client.get("/api/jeopardy/clues").json() == {"ready": False}
        res = client.post("/api/jeopardy", json={"action": "new"})
        assert res.status_code == 503 and "internet" in res.json()["message"]


# Timers ----------------------------------------------------------------------


class FakeClock:
    def __init__(self, start=1_000_000.0):
        self.t = start

    def __call__(self):
        return self.t


def test_buzz_window_is_reading_time_plus_five_seconds(game, monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(jeopardy, "now", clock)
    conn, _, party_id = started(game)
    jeopardy.open_clue(conn, party_id, first_clue(conn, party_id)["id"])
    clue = jeopardy.view(conn, party_id)["clue"]
    words = len(clue["text"].split())
    window = round(words / jeopardy.READING_WORDS_PER_SECOND, 1) + jeopardy.BUZZ_SECONDS
    assert clue["buzz_seconds"] == pytest.approx(window) and clue["buzz_left"] == pytest.approx(window)

    clock.t += window + jeopardy.BUZZ_GRACE_SECONDS + 0.1
    assert jeopardy.view(conn, party_id)["clue"]["buzz_left"] == 0
    assert jeopardy.buzz(conn, party_id, 1) is False          # too late
    jeopardy.reveal(conn, party_id)                           # the laptop moves on as usual
    jeopardy.no_points(conn, party_id)


def test_a_buzz_just_after_the_window_still_counts(game, monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(jeopardy, "now", clock)
    conn, _, party_id = started(game)
    jeopardy.open_clue(conn, party_id, first_clue(conn, party_id)["id"])
    clock.t += jeopardy.view(conn, party_id)["clue"]["buzz_seconds"] + jeopardy.BUZZ_GRACE_SECONDS / 2
    assert jeopardy.buzz(conn, party_id, 2) is True


def test_answer_clock_and_cancelled_buzz_reopens_for_five_seconds(game, monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(jeopardy, "now", clock)
    conn, _, party_id = started(game)
    jeopardy.open_clue(conn, party_id, first_clue(conn, party_id)["id"])
    clock.t += 1
    jeopardy.buzz(conn, party_id, 1)
    clock.t += 2
    clue = jeopardy.view(conn, party_id)["clue"]
    assert clue["answer_left"] == jeopardy.ANSWER_SECONDS - 2 and clue["buzz_left"] is None
    jeopardy.clear_buzz(conn, party_id)
    assert jeopardy.view(conn, party_id)["clue"]["buzz_left"] == pytest.approx(jeopardy.BUZZ_SECONDS)


# Daily Double ------------------------------------------------------------------


def daily_doubles(conn, party_id):
    game_id = jeopardy.current_game(conn, party_id)["id"]
    return conn.execute(
        "SELECT jeopardy_clue.id, row, c.col FROM jeopardy_clue JOIN jeopardy_category c ON c.id = category_id"
        " WHERE c.game_id = ? AND daily_double = 1 ORDER BY c.col",
        (game_id,),
    ).fetchall()


def test_two_daily_doubles_in_different_columns_never_in_the_top_row(game):
    conn, db, party_id = game
    jeopardy.new_game(conn, db, party_id)
    dds = daily_doubles(conn, party_id)
    assert len(dds) == jeopardy.DAILY_DOUBLES
    assert len({d["col"] for d in dds}) == len(dds)
    assert all(d["row"] >= 2 for d in dds)
    assert "daily_double" not in str(jeopardy.view(conn, party_id)["categories"])   # no spoilers


def test_swapping_a_category_keeps_its_daily_double_square(game):
    conn, db, party_id = game
    jeopardy.new_game(conn, db, party_id)
    before = daily_doubles(conn, party_id)
    jeopardy.reroll(conn, db, party_id, before[0]["col"])
    after = daily_doubles(conn, party_id)
    assert [(d["col"], d["row"]) for d in after] == [(d["col"], d["row"]) for d in before]


def test_daily_double_wager_then_clue_then_score_the_wager(game, monkeypatch):
    monkeypatch.setattr(jeopardy, "now", FakeClock())
    conn, _, party_id = started(game, ("Sharks", "Jets", "Owls"), daily_doubles=True)
    # Team 3 gets a normal clue right first, so it's the suggested team.
    normal = next(c for c in jeopardy.view(conn, party_id)["categories"][0]["clues"]
                  if c["id"] not in {d["id"] for d in daily_doubles(conn, party_id)})
    jeopardy.open_clue(conn, party_id, normal["id"])
    jeopardy.buzz(conn, party_id, 3)
    jeopardy.reveal(conn, party_id)
    jeopardy.judge(conn, party_id, True)
    owls = scores_by_team(conn, party_id)[3]

    dd = daily_doubles(conn, party_id)[0]
    jeopardy.open_clue(conn, party_id, dd["id"])
    clue = jeopardy.view(conn, party_id)["clue"]
    assert clue["phase"] == "wager" and clue["daily_double"] and clue["text"] is None
    assert clue["suggested_team"] == 3
    assert {w["team"]: w["max"] for w in clue["wager_limits"]} == {1: 1000, 2: 1000, 3: max(owls, 1000)}
    assert jeopardy.buzz(conn, party_id, 1) is False                 # no buzzers on a Daily Double
    with pytest.raises(ActionError):
        jeopardy.reveal(conn, party_id)                              # wager first
    for bad in (0, 4, 1001):
        with pytest.raises(ActionError):
            jeopardy.daily_double_wager(conn, party_id, 1, bad)

    jeopardy.daily_double_wager(conn, party_id, 1, 1000)
    clue = jeopardy.view(conn, party_id)["clue"]
    assert clue["phase"] == "buzzed" and clue["buzzed"] == 1 and clue["text"] and clue["wager"] == 1000
    assert clue["answer_seconds"] > jeopardy.ANSWER_SECONDS            # time to read it too
    jeopardy.clear_buzz(conn, party_id)                              # oops, wrong team
    assert jeopardy.view(conn, party_id)["clue"]["phase"] == "wager"
    jeopardy.daily_double_wager(conn, party_id, 2, 700)
    jeopardy.reveal(conn, party_id)
    jeopardy.judge(conn, party_id, False)
    assert scores_by_team(conn, party_id)[2] == -700

    jeopardy.undo(conn, party_id)                                    # comes back worth the wager
    clue = jeopardy.view(conn, party_id)["clue"]
    assert clue["phase"] == "revealed" and clue["wager"] == 700
    jeopardy.judge(conn, party_id, True)
    assert scores_by_team(conn, party_id)[2] == 700
    assert jeopardy.view(conn, party_id)["clue"] is None


def test_daily_double_migration_keeps_boards(data_dir):
    conn = connect(data_dir / "gamemaster.db")
    assert conn.execute("PRAGMA user_version").fetchone()[0] >= 5
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
