"""The draw: everyone plays once, in matches that suit the games (SPEC §5.4)."""

from collections import Counter
from pathlib import Path
from random import Random

import pytest

from gamemaster.night import draw, games_list

STARTER = Path(__file__).resolve().parent.parent / "games" / "starter.yaml"


@pytest.fixture
def games():
    return [g for g in games_list.read_file(STARTER) if not g["group"]]


def game(name, *play, judged=False, when="", opens=""):
    return {"name": name, "play": list(play), "judged": judged, "when": when, "opens": opens, "used": False}


@pytest.mark.parametrize("players", range(2, 25))
def test_everyone_plays_exactly_once_whatever_the_number(games, players):
    for seed in range(40):
        rng, people = Random(seed), list(range(100, 100 + players))
        wave = draw.deal([people], games, [], late=False, rng=rng)
        assert sorted(draw.players_in(wave)) == people
        for m in wave:
            assert m["kind"] in m["game"]["play"]
            sizes = tuple(len(side) for side in m["sides"])
            assert sizes == draw.SIDES.get(m["kind"], (1,) * len(sizes))
        assert len({m["game"]["name"] for m in wave}) == len(wave)
        assert sum(m["game"]["judged"] for m in wave) <= draw.JUDGED_PER_WAVE


def test_mostly_partners_and_small_teams(games):
    kinds = Counter(m["kind"] for seed in range(300)
                    for m in draw.deal([list(range(10))], games, [], False, Random(seed)))
    together = kinds["2v2"] + kinds["3v3"] + kinds["2v2v2"]
    assert together > sum(kinds.values()) / 2
    for seed in range(200):
        shape = Counter(kind for _, kind in draw.shape(10, games, Random(seed)))
        assert shape["1v1"] <= 1 and shape[draw.FREE_FOR_ALL] <= 1


def test_only_kinds_the_list_has():
    only_duels = [game(f"Duel {i}", "1v1") for i in range(4)]
    assert [k for _, k in draw.shape(8, only_duels, Random(1))] == ["1v1"] * 4
    with pytest.raises(draw.NoGame):
        draw.shape(5, only_duels, Random(1))


def test_a_played_game_stays_out_until_the_hat_is_empty():
    hat, rng = [game("A", "1v1"), game("B", "1v1"), game("C", "1v1")], Random(3)
    first = [draw.draw_game(hat, "1v1", [], [], False, rng)["name"] for _ in range(3)]
    assert sorted(first) == ["A", "B", "C"]
    assert draw.draw_game(hat, "1v1", [], [], False, rng)["name"] in "ABC"   # all back in
    assert sum(g["used"] for g in hat) == 1


def test_early_and_late_games_wait_for_their_time_while_there_is_a_choice():
    for late, never in ((False, "Late"), (True, "Early")):
        drawn = {draw.draw_game([game("Early", "1v1", when="early"), game("Late", "1v1", when="late"),
                                 game("Any", "1v1")], "1v1", [], [], late, Random(seed))["name"] for seed in range(60)}
        assert never not in drawn and len(drawn) == 2
    assert draw.draw_game([game("Late", "1v1", when="late")], "1v1", [], [], False, Random(1))["name"] == "Late"


def test_one_game_that_takes_the_tv_a_round():
    cabinet, other = game("Cabinet", "1v1", opens="roulette"), game("Sock Toss", "1v1")
    for seed in range(20):
        cabinet["used"] = other["used"] = False
        assert draw.draw_game([cabinet, other], "1v1", [], [cabinet | {"name": "Another cabinet"}], False,
                              Random(seed))["name"] == "Sock Toss"


def test_a_vetoed_game_does_not_come_straight_back():
    hat = [game("Dance", "1v1"), game("Sock Toss", "1v1", when="late")]
    for seed in range(20):
        assert draw.draw_game(hat, "1v1", [], [], False, Random(seed), refused=("Dance",))["name"] == "Sock Toss"


def test_people_who_met_are_kept_apart_when_possible(games):
    met = [f"{a}-{b}" for a in range(4) for b in range(a + 1, 4)]     # 0 to 3 have all met
    for seed in range(30):
        wave = draw.deal([list(range(8))], games, met, False, Random(seed))
        repeats = [p for m in wave for p in draw.pairs(m) if p in met]
        assert len(repeats) <= 6
    clean = sum(not [p for m in draw.deal([list(range(12))], games, ["0-1"], False, Random(s)) for p in draw.pairs(m) if p == "0-1"]
                for s in range(40))
    assert clean == 40


def wave_of(*matches):
    return [{"game": {"judged": j}, "sides": s, "judges": [], "votes": {}, "winner": None} for j, s in matches]


def test_votes_go_around_and_everyone_free_judges_something():
    half = wave_of((True, [[0], [1]]), (False, [[2, 3], [4, 5]]))
    draw.seat_judges(half, list(range(6, 13)), {6: 2, 7: 1, 8: 1, 9: 1}, Random(5))
    assert set(half[0]["judges"]) == {10, 11, 12}                     # the ones who haven't voted yet
    assert set(half[1]["judges"]) == {6, 7, 8, 9}
    assert draw.panel_votes(half[0]) and not draw.panel_votes(half[1])


def test_too_few_for_a_panel_still_watch_but_dont_vote():
    half = wave_of((True, [[0], [1]]))
    draw.seat_judges(half, [2, 3], {}, Random(1))
    assert set(half[0]["judges"]) == {2, 3} and not draw.panel_votes(half[0])


def test_a_stand_in_is_whoever_is_missed_least():
    half = wave_of((True, [[0], [1]]), (False, [[2], [3]]), (False, [[9], [10]]))
    half[0]["judges"], half[2]["judges"] = [4, 5, 6], [11, 12]
    ask = lambda match, awake, to_play=True: {draw.someone_else(half[match], half, awake, Random(s), to_play) for s in range(30)}
    assert ask(1, list(range(13))) == {7, 8}                          # nothing to do
    assert ask(1, [*range(7), 11, 12]) == {11, 12}                    # their match keeps a judge
    assert ask(1, list(range(7))) == {4, 5, 6}                        # nobody else: off a panel
    assert ask(1, list(range(7)), to_play=False) == {None}            # but not to judge something else
    assert ask(0, list(range(7))) == {4, 5, 6}                        # its own judges, at the very last
    assert ask(0, [0, 1, 2, 3]) == {None}
