"""Household Quarrel: the question file, the round rules, undo, sudden death, and the HTTP API."""

import pytest
import yaml
from fastapi.testclient import TestClient

from gamemaster import survey
from gamemaster.app import create_app
from gamemaster.db import connect
from gamemaster.party import ActionError, current_party
from gamemaster.survey.game import add_round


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


def question_on_card(conn, party_id):
    return survey.card(conn, party_id)["round"]["question"]


def plays(conn, party_id, team):
    """Win the face-off with the #1 answer (40, in the bank) and play the board."""
    survey.buzz(conn, party_id, team)
    survey.reveal(conn, party_id, 1)
    survey.take_control(conn, party_id, team)


# The question file ------------------------------------------------------------------


def test_the_repo_question_file_is_valid():
    assert len(survey.load_bank(survey.questions.BANK_FILE)) >= 30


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


def test_a_groups_own_questions_join_the_repos(tmp_path):
    repo = survey.load_bank(survey.questions.BANK_FILE)
    assert len(survey.load_questions(tmp_path)) == len(repo)
    own = [{"question": f"Name thing {n}.", "answers": {"x": 40, "y": 30, "z": 20, "w": 10}} for n in range(3)]
    own.append({"question": repo[0].question, "answers": {"x": 40, "y": 30, "z": 20, "w": 10}})
    (tmp_path / "survey.yaml").write_text(yaml.safe_dump(own, sort_keys=False))
    questions = survey.load_questions(tmp_path)
    assert len(questions) == len(own) + len(repo) - 1          # the repeat is played once
    assert questions[0].question == "Name thing 0."


# Setting up -------------------------------------------------------------------------------


def test_new_game_has_two_color_teams_and_no_answers_on_screen(conn, party_id):
    survey.new_game(conn, party_id)
    view = survey.view(conn, party_id)
    assert [t["name"] for t in view["teams"]] == ["Blue", "Red"]
    assert view["status"] == "setup" and view["rounds"] == survey.game.DEFAULT_ROUNDS
    assert view["undo"] is None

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
    assert [survey.round.multiplier(n, 4) for n in range(1, 5)] == [1, 1, 2, 3]
    assert [survey.round.multiplier(n, 3) for n in range(1, 4)] == [1, 2, 3]
    assert [survey.round.multiplier(n, 6) for n in range(1, 7)] == [1, 1, 1, 1, 2, 4]   # a longer game, a bigger finish


def test_the_big_rounds_get_big_questions(conn, party_id):
    def question(n, points):
        return survey.Question(question=f"Question {n} here?", answers=dict(zip("abcd", points, strict=True)))
    small = [question(n, (30, 20, 10, 4)) for n in range(20)]
    bank = small + [question(20, (50, 20, 15, 5)), question(21, (60, 20, 15, 5))]
    survey.new_game(conn, party_id, rounds=3)
    game = survey.current_game(conn, party_id)
    for number in (2, 3):
        add_round(conn, bank, game, number)
    totals = [r[0] for r in conn.execute("SELECT SUM(points) FROM survey_answer GROUP BY round_id ORDER BY round_id")]
    assert sorted(totals) == [90, 100]
    assert survey.view(conn, party_id)["finale"] == 3
    survey.new_game(conn, party_id, rounds=3)
    add_round(conn, small, survey.current_game(conn, party_id), 3)   # none that big: any question will do


# A round --------------------------------------------------------------------------------------


def test_faceoff_then_play_until_the_board_is_cleared(conn, party_id):
    started(conn, party_id)
    assert survey.buzz(conn, party_id, 2)
    assert not survey.buzz(conn, party_id, 1)          # too late
    survey.reveal(conn, party_id, 2)                    # 30, on the face-off: in the bank
    survey.strike(conn, party_id)                       # team 1 can't beat it
    r = rnd(conn, party_id)
    assert r["phase"] == "choose" and r["faceoff_winner"] == 2
    survey.take_control(conn, party_id, 2)
    for rank in (1, 3, 4):
        survey.reveal(conn, party_id, rank)
    r = rnd(conn, party_id)
    assert r["phase"] == "over" and r["winner"] == 2 and r["bank"] == 100
    assert survey.view(conn, party_id)["teams"][1]["score"] == 100


def test_three_strikes_then_a_steal_takes_the_bank(conn, party_id):
    started(conn, party_id)
    plays(conn, party_id, 1)                            # 40
    for _ in range(3):
        survey.strike(conn, party_id)
    assert rnd(conn, party_id)["phase"] == "steal"
    survey.reveal(conn, party_id, 4)                    # the other team: 10
    r = rnd(conn, party_id)
    assert r["phase"] == "over" and r["winner"] == 2 and r["stolen"] and r["bank"] == 40   # the steal answer adds nothing
    # The rest go up for show, for no points.
    survey.reveal_rest(conn, party_id)
    r = rnd(conn, party_id)
    assert all(a["up"] for a in r["answers"]) and r["bank"] == 40
    assert [a["scored"] for a in r["answers"]] == [True, False, False, True]


def test_a_missed_steal_leaves_the_bank_with_the_team_that_played(conn, party_id):
    started(conn, party_id)
    plays(conn, party_id, 1)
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
    survey.strike(conn, party_id)                       # both missed: the next pair buzzes
    plays(conn, party_id, 2)
    r = rnd(conn, party_id)
    assert r["faceoff_misses"] == 2 and r["strikes"] == 0 and r["phase"] == "play"


def test_the_top_answer_wins_the_faceoff_on_the_spot(conn, party_id):
    started(conn, party_id)
    survey.buzz(conn, party_id, 1)
    survey.reveal(conn, party_id, 1)
    r = rnd(conn, party_id)
    assert r["phase"] == "choose" and r["faceoff_winner"] == 1 and r["bank"] == 40


def test_the_other_player_wins_with_a_higher_answer(conn, party_id):
    started(conn, party_id)
    survey.buzz(conn, party_id, 1)
    survey.reveal(conn, party_id, 3)                    # 20: not the top, so team 2 answers
    r = rnd(conn, party_id)
    assert r["phase"] == "faceoff" and r["answering"] == 2 and r["to_beat"] == 3
    survey.reveal(conn, party_id, 2)                    # 30 beats 20
    r = rnd(conn, party_id)
    assert r["faceoff_winner"] == 2 and r["bank"] == 50


def test_a_lower_answer_loses_the_faceoff(conn, party_id):
    started(conn, party_id)
    survey.buzz(conn, party_id, 2)
    survey.reveal(conn, party_id, 2)
    survey.reveal(conn, party_id, 4)                    # team 1's 10 doesn't beat 30
    assert rnd(conn, party_id)["faceoff_winner"] == 2


def test_after_a_miss_any_answer_on_the_board_wins(conn, party_id):
    started(conn, party_id)
    survey.buzz(conn, party_id, 1)
    survey.strike(conn, party_id)
    r = rnd(conn, party_id)
    assert r["answering"] == 2 and r["second_answer"] and r["to_beat"] is None
    survey.reveal(conn, party_id, 4)
    assert rnd(conn, party_id)["faceoff_winner"] == 2


def test_both_miss_and_the_next_pair_buzzes(conn, party_id):
    started(conn, party_id)
    survey.buzz(conn, party_id, 1)
    survey.strike(conn, party_id)
    survey.strike(conn, party_id)
    r = rnd(conn, party_id)
    assert r["phase"] == "faceoff" and r["buzzed"] is None and r["answering"] is None
    assert survey.buzz(conn, party_id, 2)


def test_faceoff_answers_wait_for_a_buzz(conn, party_id):
    started(conn, party_id)
    with pytest.raises(ActionError, match="buzzed"):
        survey.reveal(conn, party_id, 1)
    with pytest.raises(ActionError, match="buzzed"):
        survey.strike(conn, party_id)


def test_the_winner_plays_or_passes(conn, party_id):
    started(conn, party_id)
    with pytest.raises(ActionError):
        survey.take_control(conn, party_id, 1)          # nobody has won the face-off yet
    survey.buzz(conn, party_id, 1)
    survey.reveal(conn, party_id, 1)
    with pytest.raises(ActionError, match="play or pass"):
        survey.reveal(conn, party_id, 2)
    survey.take_control(conn, party_id, 2)              # team 1 passes
    r = rnd(conn, party_id)
    assert r["phase"] == "play" and r["control"] == 2


def test_later_rounds_multiply_and_the_game_ends_after_the_last(conn, party_id):
    started(conn, party_id, rounds=3)
    for _ in range(3):
        plays(conn, party_id, 1)                        # 40
        for _ in range(4):
            survey.strike(conn, party_id)
        survey.next_round(conn, BANK, party_id)
    view = survey.view(conn, party_id)
    assert view["status"] == "done"
    assert view["teams"][0]["score"] == 40 * (1 + 2 + 3)
    assert view["winners"] == [1]


def test_next_round_waits_for_the_round_to_end_and_questions_dont_repeat(conn, party_id):
    started(conn, party_id)
    with pytest.raises(ActionError):
        survey.next_round(conn, BANK, party_id)
    seen = {question_on_card(conn, party_id)}
    for _ in range(3):
        plays(conn, party_id, 1)
        for rank in (2, 3, 4):
            survey.reveal(conn, party_id, rank)
        survey.next_round(conn, BANK, party_id)
        seen.add(question_on_card(conn, party_id))
    assert len(seen) == 4


def test_swap_only_before_anyone_answers(conn, party_id):
    started(conn, party_id)
    before = question_on_card(conn, party_id)
    survey.swap_question(conn, BANK, party_id)
    assert question_on_card(conn, party_id) != before
    survey.buzz(conn, party_id, 1)
    with pytest.raises(ActionError):
        survey.swap_question(conn, BANK, party_id)


def test_finish_early(conn, party_id):
    started(conn, party_id, rounds=6)
    plays(conn, party_id, 2)
    for rank in (2, 3, 4):
        survey.reveal(conn, party_id, rank)
    survey.finish_early(conn, BANK, party_id)
    view = survey.view(conn, party_id)
    assert view["status"] == "done" and view["winners"] == [2]


def test_the_judges_card_shows_every_answer(conn, party_id):
    started(conn, party_id)
    survey.buzz(conn, party_id, 1)
    survey.reveal(conn, party_id, 2)
    card = survey.card(conn, party_id)["round"]
    assert all(a["text"] and a["points"] for a in card["answers"])
    assert [a["up"] for a in card["answers"]] == [False, True, False, False]


# Undo -------------------------------------------------------------------------------------------


def test_undo_steps_back_through_moves_and_rounds(conn, party_id):
    started(conn, party_id)
    plays(conn, party_id, 1)
    for rank in (2, 3, 4):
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
    plays(conn, party_id, 1)
    for rank in (2, 3, 4):
        survey.reveal(conn, party_id, rank)
    survey.finish_early(conn, BANK, party_id)
    survey.undo(conn, party_id)
    assert survey.view(conn, party_id)["status"] == "rounds"


def test_undo_at_the_start_goes_back_to_setup_then_to_the_game_before(conn, party_id):
    survey.new_game(conn, party_id)
    with pytest.raises(ActionError):
        survey.undo(conn, party_id)                      # nothing before it
    survey.start(conn, BANK, party_id)
    plays(conn, party_id, 1)
    before = survey.view(conn, party_id)
    survey.new_game(conn, party_id)                      # by mistake
    survey.start(conn, BANK, party_id)
    survey.undo(conn, party_id)
    assert survey.view(conn, party_id)["status"] == "setup"
    survey.undo(conn, party_id)
    assert survey.view(conn, party_id) == before


def test_a_score_can_be_fixed_by_hand(conn, party_id):
    started(conn, party_id)
    survey.fix_score(conn, party_id, 2, 30)
    survey.fix_score(conn, party_id, 2, -5)
    assert [t["score"] for t in survey.view(conn, party_id)["teams"]] == [0, 25]
    with pytest.raises(ActionError):
        survey.fix_score(conn, party_id, 1, 0)


# Sudden death ---------------------------------------------------------------------------------


def finished(conn, party_id):
    started(conn, party_id, rounds=3)
    plays(conn, party_id, 1)
    for rank in (2, 3, 4):
        survey.reveal(conn, party_id, rank)
    survey.finish_early(conn, BANK, party_id)


def clear_board(conn, party_id, team):
    plays(conn, party_id, team)
    for rank in (2, 3, 4):
        survey.reveal(conn, party_id, rank)


def tied(conn, party_id):
    """Three rounds (x1, x2, x3) that end 300 to 300."""
    started(conn, party_id, rounds=3)
    clear_board(conn, party_id, 1)                      # 100
    survey.next_round(conn, BANK, party_id)
    clear_board(conn, party_id, 1)                      # 200
    survey.next_round(conn, BANK, party_id)
    clear_board(conn, party_id, 2)                      # 300
    survey.next_round(conn, BANK, party_id)


def test_a_tie_goes_to_sudden_death(conn, party_id):
    tied(conn, party_id)
    view = survey.view(conn, party_id)
    r = view["round"]
    assert view["status"] == "rounds" and [t["score"] for t in view["teams"]] == [300, 300]
    assert r["sudden_death"] and r["number"] == 4 and r["multiplier"] == survey.game.SUDDEN_DEATH_MULTIPLIER
    assert [a["rank"] for a in r["answers"]] == [1]     # only the top answer is on the board
    survey.buzz(conn, party_id, 2)
    with pytest.raises(ActionError, match="only the #1"):
        survey.reveal(conn, party_id, 2)
    survey.strike(conn, party_id)                       # team 2 misses: team 1's turn
    survey.reveal(conn, party_id, 1)
    r = rnd(conn, party_id)
    assert r["phase"] == "over" and r["winner"] == 1 and r["pot"] == 40 * 3
    survey.next_round(conn, BANK, party_id)
    view = survey.view(conn, party_id)
    assert view["status"] == "done" and view["winners"] == [1]


def test_sudden_death_rebuzzes_when_both_miss(conn, party_id):
    tied(conn, party_id)
    survey.buzz(conn, party_id, 1)
    survey.strike(conn, party_id)
    survey.strike(conn, party_id)
    r = rnd(conn, party_id)
    assert r["phase"] == "faceoff" and r["buzzed"] is None
    survey.buzz(conn, party_id, 2)
    survey.reveal(conn, party_id, 1)
    assert rnd(conn, party_id)["winner"] == 2


def test_ending_early_on_a_tie_goes_to_sudden_death(conn, party_id):
    started(conn, party_id, rounds=6)
    clear_board(conn, party_id, 1)
    survey.next_round(conn, BANK, party_id)
    clear_board(conn, party_id, 2)
    survey.finish_early(conn, BANK, party_id)
    r = rnd(conn, party_id)
    assert r["sudden_death"] and r["number"] == 3
    survey.undo(conn, party_id)                         # back to round 2, finished
    r = rnd(conn, party_id)
    assert r["number"] == 2 and r["phase"] == "over" and not r["sudden_death"]


def test_no_sudden_death_without_a_tie(conn, party_id):
    finished(conn, party_id)
    assert survey.view(conn, party_id)["status"] == "done"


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
        assert post(action="buzz", team=1).status_code == 200
        card = client.get("/api/survey/card").json()["card"]["round"]
        assert all(a["text"] for a in card["answers"])
        assert post(action="reveal", rank=1).status_code == 200
        res = post(action="reveal", rank=1)
        assert res.status_code == 409 and "already up" in res.json()["message"]
        assert post(action="dance").status_code == 400
        assert client.get("/survey").status_code == 200
        assert client.get("/judge").status_code == 200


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


def test_play_again_after_ending_early(conn, party_id):
    finished(conn, party_id)                            # 3 rounds set, ended after round 1
    assert survey.view(conn, party_id)["rounds"] == 3
    survey.new_game(conn, party_id)
    view = survey.view(conn, party_id)
    assert view["status"] == "setup" and view["rounds"] == 3


def test_play_again_after_an_older_game_stored_too_few_rounds(conn, party_id):
    finished(conn, party_id)
    conn.execute("UPDATE survey_game SET rounds = 2")   # what ending early used to save
    survey.new_game(conn, party_id)
    assert survey.view(conn, party_id)["rounds"] == survey.game.DEFAULT_ROUNDS


def test_a_faceoff_tie_on_points_goes_to_the_first_answer():
    points = {1: 40, 2: 20, 3: 20, 4: 10}
    moves = [{"kind": "buzz", "team": 1}, {"kind": "reveal", "rank": 3}, {"kind": "reveal", "rank": 2}]
    assert survey.round.replay(points, moves).faceoff_winner == 1      # 20 doesn't beat 20
    moves[2] = {"kind": "reveal", "rank": 1}
    assert survey.round.replay(points, moves).faceoff_winner == 2      # but 40 does


# The question waits for the judge ---------------------------------------------------------


def test_the_question_stays_off_the_tv_until_the_judge_shows_it(conn, party_id):
    before = started(conn, party_id)["round"]
    assert before["question"] is None and not before["question_shown"]
    question = question_on_card(conn, party_id)
    assert question                                             # the judge reads it off the card
    survey.show_question(conn, party_id)
    survey.show_question(conn, party_id)                        # a second tap is harmless
    assert rnd(conn, party_id)["question"] == question


def test_the_judge_gets_the_answers_once_the_question_is_read_out(conn, party_id):
    def answers():
        return [a["text"] for a in survey.card(conn, party_id)["round"]["answers"]]
    started(conn, party_id)
    assert not any(answers())
    survey.show_question(conn, party_id)
    assert all(answers())
    survey.undo(conn, party_id)                                 # back to setup, and in again: hidden or not, never half
    survey.start(conn, BANK, party_id)
    survey.swap_question(conn, BANK, party_id)
    assert not any(answers())
    survey.buzz(conn, party_id, 1)                              # someone knew it halfway through
    assert all(answers())


def test_a_buzz_mid_question_leaves_it_hidden_until_shown_or_the_faceoff_is_won(conn, party_id):
    started(conn, party_id)
    survey.buzz(conn, party_id, 1)
    assert rnd(conn, party_id)["question"] is None
    survey.reveal(conn, party_id, 1)
    assert rnd(conn, party_id)["phase"] == "choose"
    assert rnd(conn, party_id)["question"]


def test_a_swapped_question_and_the_next_round_start_hidden(conn, party_id):
    started(conn, party_id)
    survey.show_question(conn, party_id)
    survey.swap_question(conn, BANK, party_id)
    assert rnd(conn, party_id)["question"] is None
    plays(conn, party_id, 1)
    for rank in (2, 3, 4):
        survey.reveal(conn, party_id, rank)
    survey.next_round(conn, BANK, party_id)
    assert rnd(conn, party_id)["question"] is None


def test_show_question_over_http(tmp_path):
    with TestClient(create_app(data_dir=tmp_path)) as client:
        for action in ("new", "start", "show_question"):
            assert client.post("/api/survey", json={"action": action}).status_code == 200
        assert client.get("/api/survey/card").json()["card"]["round"]["question_shown"]


def test_a_new_game_keeps_the_team_names_or_starts_them_over(conn, party_id):
    survey.new_game(conn, party_id)
    survey.rename_team(conn, party_id, 1, "Sharks")
    names = lambda: [t["name"] for t in survey.view(conn, party_id)["teams"]]
    survey.new_game(conn, party_id)
    assert names() == ["Sharks", "Red"]
    survey.new_game(conn, party_id, fresh_names=True)
    assert names() == ["Blue", "Red"]
