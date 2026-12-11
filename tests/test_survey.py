"""Household Quarrel: the question file, the round rules, undo, the bonus round, and the HTTP API."""

import pytest
import yaml
from fastapi.testclient import TestClient

from gamemaster import survey
from gamemaster.app import create_app
from gamemaster.db import connect
from gamemaster.party import ActionError, current_party


def question(n, points=(40, 30, 20, 10)):
    return survey.Question(question=f"Name thing number {n}.", answers={f"Q{n} answer {i + 1}": p for i, p in enumerate(points)})


BANK = [question(n) for n in range(20)]


@pytest.fixture
def conn():
    return connect(":memory:")


@pytest.fixture
def party_id(conn):
    return current_party(conn)["id"]


def started(conn, party_id, rounds=4):
    survey.new_game(conn, party_id, rounds)
    survey.start(conn, BANK, party_id)
    return survey.view(conn, party_id)


def rnd(conn, party_id):
    return survey.view(conn, party_id)["round"]


# The question file ------------------------------------------------------------------


def test_the_repo_question_file_is_valid():
    bank = survey.load_bank(survey.BANK_FILE)
    assert len(bank) >= 60


@pytest.mark.parametrize("answers, problem", [
    ({"a": 50, "b": 30, "c": 10}, "4 to 8"),
    ({"a": 10, "b": 30, "c": 20, "d": 5}, "most points"),
    ({"a": 50, "b": 40, "c": 20, "d": 10}, "out of 100"),
    ({"a": 50, "b": 40, "c": 5, "d": 0}, "out of 100"),
])
def test_bad_questions_are_refused_with_the_reason(tmp_path, answers, problem):
    good = [{"question": f"Name thing {n}.", "answers": {"x": 40, "y": 30, "z": 20, "w": 10}} for n in range(10)]
    path = tmp_path / "q.yaml"
    path.write_text(yaml.safe_dump(good + [{"question": "Name a bad one.", "answers": answers}], sort_keys=False))
    with pytest.raises(ValueError, match=problem):
        survey.load_bank(path)


def test_repeated_questions_are_refused(tmp_path):
    item = {"question": "Name a thing.", "answers": {"x": 40, "y": 30, "z": 20, "w": 10}}
    path = tmp_path / "q.yaml"
    path.write_text(yaml.safe_dump([item] * 10, sort_keys=False))
    with pytest.raises(ValueError, match="repeat"):
        survey.load_bank(path)


def test_a_groups_own_file_wins(tmp_path):
    assert survey.bank_path(tmp_path) == survey.BANK_FILE
    (tmp_path / "survey.yaml").write_text("[]")
    assert survey.bank_path(tmp_path) == tmp_path / "survey.yaml"


# Setting up -------------------------------------------------------------------------------


def test_new_game_has_two_color_teams_and_no_answers_on_screen(conn, party_id):
    survey.new_game(conn, party_id)
    view = survey.view(conn, party_id)
    assert [t["name"] for t in view["teams"]] == ["Blue", "Red"]
    assert view["status"] == "setup" and view["rounds"] == survey.DEFAULT_ROUNDS
    assert not view["can_undo"]

    v = started(conn, party_id)
    assert v["round"]["number"] == 1
    assert all(a["text"] is None and a["points"] is None for a in v["round"]["answers"])


def test_names_and_rounds_carry_over_to_the_next_game(conn, party_id):
    survey.new_game(conn, party_id)
    survey.rename_team(conn, party_id, 1, "  Sharks ")
    survey.set_rounds(conn, party_id, 5)
    survey.new_game(conn, party_id)
    view = survey.view(conn, party_id)
    assert view["teams"][0]["name"] == "Sharks" and view["rounds"] == 5
    with pytest.raises(ActionError):
        survey.rename_team(conn, party_id, 2, "sharks")
    with pytest.raises(ActionError):
        survey.set_rounds(conn, party_id, 9)


def test_multipliers_count_up_at_the_end():
    assert [survey.multiplier(n, 4) for n in range(1, 5)] == [1, 1, 2, 3]
    assert [survey.multiplier(n, 3) for n in range(1, 4)] == [1, 2, 3]


# A round --------------------------------------------------------------------------------------


def test_faceoff_then_play_until_the_board_is_cleared(conn, party_id):
    started(conn, party_id)
    assert survey.buzz(conn, party_id, 2)
    assert not survey.buzz(conn, party_id, 1)          # too late
    survey.reveal(conn, party_id, 2)                    # 30, on the face-off: in the bank
    survey.take_control(conn, party_id, 2)
    for rank in (1, 3, 4):
        survey.reveal(conn, party_id, rank)
    r = rnd(conn, party_id)
    assert r["phase"] == "over" and r["winner"] == 2 and r["bank"] == 100
    assert survey.view(conn, party_id)["teams"][1]["score"] == 100


def test_three_strikes_then_a_steal_takes_the_bank(conn, party_id):
    started(conn, party_id)
    survey.take_control(conn, party_id, 1)
    survey.reveal(conn, party_id, 1)                    # 40
    for _ in range(3):
        survey.strike(conn, party_id)
    assert rnd(conn, party_id)["phase"] == "steal"
    survey.reveal(conn, party_id, 4)                    # the other team: 10
    r = rnd(conn, party_id)
    assert r["phase"] == "over" and r["winner"] == 2 and r["stolen"] and r["bank"] == 50
    # The rest go up for show, for no points.
    survey.reveal_rest(conn, party_id)
    r = rnd(conn, party_id)
    assert all(a["up"] for a in r["answers"]) and r["bank"] == 50
    assert [a["scored"] for a in r["answers"]] == [True, False, False, True]


def test_a_missed_steal_leaves_the_bank_with_the_team_that_played(conn, party_id):
    started(conn, party_id)
    survey.take_control(conn, party_id, 1)
    survey.reveal(conn, party_id, 3)
    for _ in range(4):
        survey.strike(conn, party_id)                   # three, then the steal misses
    r = rnd(conn, party_id)
    assert r["winner"] == 1 and r["steal_missed"]
    with pytest.raises(ActionError):
        survey.strike(conn, party_id)


def test_faceoff_misses_are_not_strikes(conn, party_id):
    started(conn, party_id)
    survey.buzz(conn, party_id, 1)
    survey.strike(conn, party_id)
    survey.strike(conn, party_id)
    survey.take_control(conn, party_id, 2)
    r = rnd(conn, party_id)
    assert r["faceoff_misses"] == 2 and r["strikes"] == 0 and r["phase"] == "play"


def test_later_rounds_multiply_and_the_game_ends_after_the_last(conn, party_id):
    started(conn, party_id, rounds=3)
    for n in range(3):
        survey.take_control(conn, party_id, 1)
        survey.reveal(conn, party_id, 4)                # 10
        for _ in range(4):
            survey.strike(conn, party_id)
        survey.next_round(conn, BANK, party_id)
    view = survey.view(conn, party_id)
    assert view["status"] == "done"
    assert view["teams"][0]["score"] == 10 * (1 + 2 + 3)
    assert view["winners"] == [1]


def test_next_round_waits_for_the_round_to_end_and_questions_dont_repeat(conn, party_id):
    started(conn, party_id)
    with pytest.raises(ActionError):
        survey.next_round(conn, BANK, party_id)
    seen = {rnd(conn, party_id)["question"]}
    for _ in range(3):
        survey.take_control(conn, party_id, 1)
        for rank in (1, 2, 3, 4):
            survey.reveal(conn, party_id, rank)
        survey.next_round(conn, BANK, party_id)
        seen.add(rnd(conn, party_id)["question"])
    assert len(seen) == 4


def test_swap_only_before_anyone_answers(conn, party_id):
    started(conn, party_id)
    before = rnd(conn, party_id)["question"]
    survey.swap_question(conn, BANK, party_id)
    assert rnd(conn, party_id)["question"] != before
    survey.buzz(conn, party_id, 1)
    with pytest.raises(ActionError):
        survey.swap_question(conn, BANK, party_id)


def test_finish_early(conn, party_id):
    started(conn, party_id, rounds=6)
    survey.take_control(conn, party_id, 2)
    for rank in (1, 2, 3, 4):
        survey.reveal(conn, party_id, rank)
    survey.finish_early(conn, party_id)
    view = survey.view(conn, party_id)
    assert view["status"] == "done" and view["winners"] == [2]


def test_the_judges_card_shows_every_answer(conn, party_id):
    started(conn, party_id)
    survey.reveal(conn, party_id, 2)
    card = survey.card(conn, party_id)["round"]
    assert all(a["text"] and a["points"] for a in card["answers"])
    assert [a["up"] for a in card["answers"]] == [False, True, False, False]


# Undo -------------------------------------------------------------------------------------------


def test_undo_steps_back_through_moves_and_rounds(conn, party_id):
    started(conn, party_id)
    survey.take_control(conn, party_id, 1)
    for rank in (1, 2, 3, 4):
        survey.reveal(conn, party_id, rank)
    assert survey.view(conn, party_id)["teams"][0]["score"] == 100
    survey.undo(conn, party_id)                          # the last reveal
    r = rnd(conn, party_id)
    assert r["phase"] == "play" and r["bank"] == 90
    assert survey.view(conn, party_id)["teams"][0]["score"] == 0   # no winner yet
    survey.reveal(conn, party_id, 4)
    survey.next_round(conn, BANK, party_id)
    assert rnd(conn, party_id)["number"] == 2
    survey.undo(conn, party_id)                          # back to round 1, finished
    r = rnd(conn, party_id)
    assert r["number"] == 1 and r["phase"] == "over"


def test_undo_from_the_final_scores_goes_back_to_the_last_round(conn, party_id):
    started(conn, party_id, rounds=3)
    survey.take_control(conn, party_id, 1)
    for rank in (1, 2, 3, 4):
        survey.reveal(conn, party_id, rank)
    survey.finish_early(conn, party_id)
    survey.undo(conn, party_id)
    assert survey.view(conn, party_id)["status"] == "rounds"


def test_nothing_to_undo_at_the_start(conn, party_id):
    started(conn, party_id)
    with pytest.raises(ActionError):
        survey.undo(conn, party_id)


# The bonus round ------------------------------------------------------------------------------


def finished(conn, party_id):
    started(conn, party_id, rounds=3)
    survey.take_control(conn, party_id, 1)
    for rank in (1, 2, 3, 4):
        survey.reveal(conn, party_id, rank)
    survey.finish_early(conn, party_id)


@pytest.fixture
def clock(monkeypatch):
    t = [1000.0]
    monkeypatch.setattr(survey, "now", lambda: t[0])
    return t


def bonus(conn, party_id):
    return survey.view(conn, party_id)["bonus"]


def card_bonus(conn, party_id):
    return survey.card(conn, party_id)["bonus"]


def test_bonus_round_picks_during_the_clock_then_reveals(conn, party_id, clock):
    finished(conn, party_id)
    survey.start_bonus(conn, BANK, party_id, 1)
    b = bonus(conn, party_id)
    assert b["phase"] == "ready1" and len(b["questions"]) == survey.BONUS_QUESTIONS
    assert all(q["answers"] is None for q in b["questions"])        # the TV shows no answers
    assert all(q["answers"] for q in card_bonus(conn, party_id)["questions"])   # the judge's card does

    survey.bonus_clock(conn, party_id)
    clock[0] += 5
    assert bonus(conn, party_id)["seconds_left"] == survey.BONUS_SECONDS[1] - 5
    survey.bonus_pick(conn, party_id, 1)                # the judge taps answers as they're said
    survey.bonus_pick(conn, party_id, 2)
    b = bonus(conn, party_id)
    assert b["phase"] == "clock1" and b["answering"] == 3
    # On the TV: answers are in, but covered, and no points.
    assert b["questions"][0]["said"][1] == {"rank": None, "text": None, "points": None} and b["total"] == 0
    assert card_bonus(conn, party_id)["questions"][0]["said"][1]["points"] == 40

    survey.bonus_stop(conn, party_id)                   # time's up after two answers
    survey.bonus_reveal(conn, party_id)                 # 40
    b = bonus(conn, party_id)
    assert b["scoring"] == 2 and b["total"] == 40 and b["questions"][0]["said"][1]["text"]
    assert b["questions"][1]["said"][1]["text"] is None  # not revealed yet
    survey.bonus_reveal(conn, party_id)                 # 30
    with pytest.raises(ActionError, match="pick what they said"):
        survey.bonus_reveal(conn, party_id)             # question 3: no answer in time
    assert bonus(conn, party_id)["questions"][2]["answers"]   # so the TV offers the choices
    for _ in range(3):
        survey.bonus_pick(conn, party_id, None)         # each shows at once
    b = bonus(conn, party_id)
    assert b["phase"] == "judge1" and b["scoring"] is None and b["total"] == 70   # player 1's total, all up
    survey.bonus_next(conn, party_id)
    assert bonus(conn, party_id)["phase"] == "ready2"


def test_bonus_round_player_two_covers_player_one_and_cant_repeat(conn, party_id, clock):
    finished(conn, party_id)
    survey.start_bonus(conn, BANK, party_id, 1)
    survey.bonus_clock(conn, party_id)
    for _ in range(5):
        survey.bonus_pick(conn, party_id, 1)            # 40 each: 200
    assert bonus(conn, party_id)["phase"] == "judge1"   # all five in: the clock stops by itself
    for _ in range(5):
        survey.bonus_reveal(conn, party_id)
    with pytest.raises(ActionError):
        survey.bonus_reveal(conn, party_id)             # nothing left to reveal
    survey.bonus_next(conn, party_id)
    b = bonus(conn, party_id)
    assert b["phase"] == "ready2" and b["total"] == 200
    assert all(q["said"][1]["text"] is None for q in b["questions"])   # covered for player 2
    assert b["total"] == 200                            # but the total stays on screen

    survey.bonus_clock(conn, party_id)
    with pytest.raises(ActionError, match="already said"):
        survey.bonus_pick(conn, party_id, 1)
    for _ in range(5):
        survey.bonus_pick(conn, party_id, None)
    for _ in range(5):
        survey.bonus_reveal(conn, party_id)
    b = bonus(conn, party_id)
    assert b["phase"] == "over" and b["total"] == 200 and b["won"]
    assert b["questions"][0]["said"][1]["text"]           # uncovered again


def test_bonus_round_under_the_target_doesnt_win(conn, party_id, clock):
    finished(conn, party_id)
    survey.start_bonus(conn, BANK, party_id, 2)
    for rank in (4, None):                              # player 1: 10 each; player 2: nothing
        survey.bonus_clock(conn, party_id)
        survey.bonus_stop(conn, party_id)
        for _ in range(5):
            survey.bonus_pick(conn, party_id, rank)
        if rank:
            survey.bonus_next(conn, party_id)
    b = bonus(conn, party_id)
    assert b["phase"] == "over" and b["total"] == 50
    assert not b["won"]


def test_bonus_undo_walks_back(conn, party_id, clock):
    finished(conn, party_id)
    survey.start_bonus(conn, BANK, party_id, 2)
    survey.bonus_clock(conn, party_id)
    survey.undo(conn, party_id)                          # the clock started by mistake
    assert bonus(conn, party_id)["phase"] == "ready1"
    survey.bonus_clock(conn, party_id)
    survey.bonus_pick(conn, party_id, 2)
    survey.bonus_pick(conn, party_id, 3)
    survey.undo(conn, party_id)                          # a mistap during the clock
    assert bonus(conn, party_id)["answering"] == 2
    survey.bonus_pick(conn, party_id, 1)
    survey.bonus_stop(conn, party_id)
    survey.bonus_reveal(conn, party_id)
    survey.undo(conn, party_id)                          # the reveal
    assert bonus(conn, party_id)["scoring"] == 1
    survey.undo(conn, party_id)                          # back to the finished clock, picks kept
    b = bonus(conn, party_id)
    assert b["phase"] == "clock1" and b["answering"] == 3
    survey.undo(conn, party_id)
    survey.undo(conn, party_id)                          # both picks gone
    survey.undo(conn, party_id)                          # the clock
    assert bonus(conn, party_id)["phase"] == "ready1"
    survey.undo(conn, party_id)                          # no bonus round after all
    view = survey.view(conn, party_id)
    assert view["status"] == "done" and view["bonus"] is None


def test_bonus_undo_from_the_end_and_between_players(conn, party_id, clock):
    finished(conn, party_id)
    survey.start_bonus(conn, BANK, party_id, 1)
    for _player in (1, 2):
        survey.bonus_clock(conn, party_id)
        for rank in (1, 2, 3, 4, 4):
            survey.bonus_pick(conn, party_id, rank if _player == 1 else None)
        for _ in range(5):
            survey.bonus_reveal(conn, party_id)
        if _player == 1:
            with pytest.raises(ActionError):
                survey.bonus_clock(conn, party_id)      # player 2 waits for bonus_next
            survey.bonus_next(conn, party_id)
            survey.undo(conn, party_id)                 # back to player 1's total
            assert bonus(conn, party_id)["phase"] == "judge1"
            survey.bonus_next(conn, party_id)
    assert bonus(conn, party_id)["phase"] == "over"
    survey.undo(conn, party_id)
    b = bonus(conn, party_id)
    assert b["phase"] == "judge2" and b["scoring"] == 5
    survey.bonus_reveal(conn, party_id)
    assert bonus(conn, party_id)["phase"] == "over"


def test_bonus_actions_refused_at_the_wrong_time(conn, party_id, clock):
    finished(conn, party_id)
    survey.start_bonus(conn, BANK, party_id, 1)
    with pytest.raises(ActionError):
        survey.bonus_pick(conn, party_id, 1)            # before the clock
    with pytest.raises(ActionError):
        survey.bonus_reveal(conn, party_id)
    with pytest.raises(ActionError):
        survey.bonus_stop(conn, party_id)
    survey.bonus_clock(conn, party_id)
    with pytest.raises(ActionError):
        survey.bonus_clock(conn, party_id)
    with pytest.raises(ActionError):
        survey.bonus_pick(conn, party_id, 99)


# Over HTTP --------------------------------------------------------------------------------------


def test_http_flow_and_the_tv_never_gets_hidden_answers(tmp_path):
    with TestClient(create_app(data_dir=tmp_path, port=8765)) as client:
        post = lambda **body: client.post("/api/survey", json=body)  # noqa: E731
        assert post(action="new").status_code == 200
        assert post(action="start").status_code == 200
        with client.websocket_connect("/ws") as ws:
            while (msg := ws.receive_json())["type"] != "state":
                pass
            answers = msg["state"]["survey"]["round"]["answers"]
            assert all(a["text"] is None for a in answers)
        card = client.get("/api/survey/card").json()["card"]["round"]
        assert all(a["text"] for a in card["answers"])
        assert post(action="buzz", team=1).status_code == 200
        assert post(action="reveal", rank=1).status_code == 200
        res = post(action="reveal", rank=1)
        assert res.status_code == 409 and "already up" in res.json()["message"]
        assert post(action="dance").status_code == 400
        assert client.get("/survey").status_code == 200
        assert client.get("/card").status_code == 200


def test_phones_buzz_the_faceoff_over_the_socket(tmp_path):
    with TestClient(create_app(data_dir=tmp_path, port=8765)) as client:
        client.post("/api/survey", json={"action": "new"})
        client.post("/api/survey", json={"action": "start"})
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "buzz", "game": "survey", "team": 2})
            ws.send_json({"type": "buzz", "game": "survey", "team": 1})   # too late
            ws.send_json({"type": "sync"})
            while True:
                msg = ws.receive_json()
                if msg["type"] == "state" and msg["state"]["survey"]["round"]["buzzed"]:
                    break
        assert msg["state"]["survey"]["round"]["buzzed"] == 2
        assert "game=survey" in client.get("/api/info").json()["survey_buzz_url"]
        assert client.get("/qr.svg?to=survey-buzz").status_code == 200


def test_play_again_after_ending_early_and_the_bonus_round(conn, party_id):
    finished(conn, party_id)                            # 3 rounds set, ended after round 1
    assert survey.view(conn, party_id)["rounds"] == 3
    survey.start_bonus(conn, BANK, party_id, 1)
    survey.new_game(conn, party_id)
    view = survey.view(conn, party_id)
    assert view["status"] == "setup" and view["rounds"] == 3


def test_play_again_after_an_older_game_stored_too_few_rounds(conn, party_id):
    finished(conn, party_id)
    conn.execute("UPDATE survey_game SET rounds = 2")   # what ending early used to save
    survey.new_game(conn, party_id)
    assert survey.view(conn, party_id)["rounds"] == survey.DEFAULT_ROUNDS
