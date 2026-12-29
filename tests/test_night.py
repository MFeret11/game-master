"""The night: what a tap does, what Undo takes back, and what no screen may see (SPEC §5)."""

import json
import random
import time
from pathlib import Path

import pytest

from gamemaster import clock, night, party
from gamemaster.db import connect
from gamemaster.night import document, draw, final, games_list, rounds, setup

STARTER = Path(__file__).resolve().parent.parent / "games" / "starter.yaml"
NAMES = ["Sam", "Jordan", "Alex", "Casey", "Morgan", "Taylor", "Riley", "Drew", "Quinn", "Avery", "Jamie", "Robin",
         "Kerry", "Lee", "Noel", "Pat", "Shay", "Terry"]


class Night:
    """A night with a tablet: taps carry the step that's on its screen."""

    def __init__(self, path, players=18, teams=2, seed=1):
        document.rng.seed(seed)
        self.path = path
        self.conn = connect(path)
        self.party = party.current_party(self.conn)["id"]
        night.start_new(self.conn, self.party, games_list.read_file(STARTER))
        for name in NAMES[:players]:
            self.tap("add_player", name=name)
        self.tap("count_teams", count=teams)

    def tap(self, action, **args):
        return night.act(self.conn, self.party, action, None if action in ("undo",) else self.now["at"], **args)

    @property
    def now(self):
        return night.current(self.conn, self.party)[1]

    @property
    def view(self):
        return night.view(self.conn, self.party)

    def restart(self):
        self.conn.close()
        self.conn = connect(self.path)

    def to_teams(self):
        self.tap("captains")
        if self.now["phase"] == "captains":
            self.tap("drawn")
        self.tap("draft_rest")

    def end_break(self):
        state = self.now
        state["until"] = time.time()
        self.conn.execute("UPDATE night SET state = ? WHERE id = (SELECT MAX(id) FROM night)", (json.dumps(state),))
        self.tap("rest_over")

    def play_group(self, side=0):
        self.tap("roll")
        self.tap("drawn")
        self.tap("side_won", side=side)

    def to_wave(self):
        self.tap("roll")
        self.tap("drawn")
        self.tap("names")
        self.tap("drawn")

    def settle(self, rng=random.Random(2)):
        for i, m in enumerate(self.now["matches"]):
            while (m := self.now["matches"][i])["winner"] is None:
                side = rng.randrange(len(m["sides"]))
                waiting = [j for j in m["judges"] if str(j) not in m["votes"]]
                self.tap("vote", match=i, player=waiting[0], side=side) if waiting else self.tap("won", match=i, side=side)

    def to_challenges(self):
        self.to_teams()
        self.tap("start")
        self.play_group()
        self.end_break()


@pytest.fixture
def tonight(tmp_path):
    return Night(tmp_path / "gm.db")


def refused(tonight, action, code, **args):
    before = tonight.now
    with pytest.raises(party.ActionError) as err:
        tonight.tap(action, **args)
    assert err.value.code == code
    assert tonight.now == before, "a refused tap changed something"


# Before the first round ---------------------------------------------------------------


@pytest.mark.parametrize("teams", [2, 3, 4])
def test_the_draft_goes_down_and_back_up_and_ends_even(tmp_path, teams):
    n = Night(tmp_path / "gm.db", teams=teams)
    n.tap("captain", player=3)
    n.tap("captains")
    assert n.view["shown"] == 1 and n.now["captains"][0] == 3   # tapped by hand: nothing to reveal
    n.tap("drawn")
    turns = []
    while n.now["phase"] == "draft":
        turns.append(n.view["picking"])
        n.tap("draft", player=setup.undrafted(n.now)[0])
    assert turns[teams:2 * teams] == turns[:teams][::-1]
    sizes = [len(document.on_team(n.now, t)) for t in range(teams)]
    assert sum(sizes) == 18 and max(sizes) - min(sizes) <= 1
    assert all(document.on_team(n.now, t).count(c) for t, c in enumerate(n.now["captains"]))


def test_names_are_checked(tonight):
    refused(tonight, "add_player", "name_taken", name="sam")
    refused(tonight, "add_player", "bad_name", name="  ")
    refused(tonight, "add_player", "bad_name", name="Bartholomew the Third")
    tonight.tap("rename_player", player=0, name="Sammy")
    tonight.tap("captain", player=5)
    tonight.tap("remove_player", player=0)
    assert tonight.now["players"][0]["name"] == "Jordan"
    assert [tonight.now["players"][c]["name"] for c in tonight.now["captains"]] == ["Taylor"]   # still the same person


def test_too_few_players_cant_start(tmp_path):
    refused(Night(tmp_path / "gm.db", players=5), "captains", "too_few")


# Taps that come at the wrong time -----------------------------------------------------


def test_a_double_tap_counts_once(tonight):
    tonight.to_teams()
    at = tonight.now["at"]
    night.act(tonight.conn, tonight.party, "start", at)
    with pytest.raises(party.ActionError) as err:
        night.act(tonight.conn, tonight.party, "start", at)
    assert err.value.code == "moved_on" and tonight.now["round"] == 1


def test_an_action_from_another_part_of_the_night_is_refused(tonight):
    refused(tonight, "won", "moved_on", match=0, side=0)
    refused(tonight, "dance", "bad_action")


def test_the_tv_cant_end_a_break_that_got_longer(tonight):
    tonight.to_teams()
    tonight.tap("start")
    tonight.play_group()
    refused(tonight, "rest_over", "too_soon")
    before = tonight.view["left"]
    tonight.tap("more_time")
    assert tonight.view["left"] == pytest.approx(before + rounds.MORE_SECONDS, abs=2)
    tonight.tap("call_back", song=30)
    assert tonight.view["left"] == pytest.approx(30, abs=1)


# Group games ----------------------------------------------------------------------------


@pytest.mark.parametrize("teams, sides", [(2, 2), (3, 2), (4, 2)])
def test_a_game_for_two_sides_works_with_any_number_of_teams(tmp_path, teams, sides):
    n = Night(tmp_path / "gm.db", teams=teams)
    n.to_teams()
    n.tap("start")
    n.tap("choose_group", name="Household Quarrel")
    got = n.now["sides"]
    assert len(got) == sides
    everyone = [p for side in got for p in side["players"]]
    assert sorted(everyone) == list(range(18)) and abs(len(got[0]["players"]) - len(got[1]["players"])) <= 2
    n.tap("side_won", side=1)
    assert {p for p, points in document.scores(n.now).items() if points} == set(got[1]["players"])


def test_the_night_opens_with_the_opener(tmp_path):
    for seed in range(5):
        n = Night(tmp_path / f"{seed}.db", seed=seed)
        n.to_teams()
        n.tap("start")
        n.tap("roll")
        assert n.now["pick"]["name"] == "Flip Cup"


# Challenges -------------------------------------------------------------------------------


def test_one_veto_and_the_refused_game_goes_back_in_the_hat(tonight):
    tonight.to_challenges()
    tonight.tap("roll")
    tonight.tap("drawn")
    before = tonight.now["matches"][1]["game"]["name"]
    tonight.tap("veto", match=1)
    after = tonight.now["matches"][1]["game"]["name"]
    used = {g["name"]: g["used"] for g in tonight.now["challenges"]}
    assert after != before and used[after] and not used[before]
    assert tonight.now["spin"]["match"] == 1
    refused(tonight, "veto", "vetoed", match=0)


def test_a_reroll_keeps_the_players_and_happens_once(tonight):
    tonight.to_challenges()
    tonight.to_wave()
    before = tonight.now["matches"]
    tonight.tap("reroll", match=0)
    after = tonight.now["matches"]
    assert after[0]["sides"] == before[0]["sides"] and after[0]["game"]["name"] != before[0]["game"]["name"]
    assert [m["judges"] for m in after[1:]] == [m["judges"] for m in before[1:]]   # nobody else's judges change
    refused(tonight, "reroll", "rerolled", match=0)


def test_a_stand_in_takes_the_place_and_the_point(tonight):
    tonight.to_challenges()
    tonight.to_wave()
    gone = tonight.now["matches"][0]["sides"][0][0]
    tonight.tap("stand_in", match=0, player=gone)
    playing = draw.players_in(tonight.now["matches"])
    new = tonight.now["spin"]["player"]
    assert gone not in playing and playing.count(new) == 1
    assert all(new not in m["judges"] for m in tonight.now["matches"])
    refused(tonight, "stand_in", "not_playing", match=0, player=gone)


def judged_match(tmp_path, kind=None):
    for seed in range(200):
        n = Night(tmp_path / f"{seed}.db", seed=seed)
        n.to_challenges()
        n.to_wave()
        for i, m in enumerate(n.now["matches"]):
            if m["judges"] and (kind is None or m["kind"] == kind):
                n.tap("clock")
                return n, i
        n.conn.close()
    raise AssertionError("no judged match came up")


def test_three_secret_votes_decide_and_only_judges_vote(tmp_path):
    n, i = judged_match(tmp_path)
    m = n.now["matches"][i]
    a, b, c = m["judges"]
    refused(n, "won", "judged", match=i, side=0)
    refused(n, "vote", "not_judge", match=i, player=m["sides"][0][0], side=0)
    n.tap("vote", match=i, player=a, side=1)
    refused(n, "vote", "voted", match=i, player=a, side=0)
    n.tap("vote", match=i, player=b, side=0)
    seen = json.dumps(n.view)
    assert n.view["matches"][i]["voted"] == [a, b] and "votes" not in seen
    assert n.now["matches"][i]["winner"] is None
    n.tap("vote", match=i, player=c, side=1)
    assert n.now["matches"][i]["winner"] == 1
    assert "2" not in n.now["said"]["text"].split()                      # who won, never the count


def test_a_vote_each_goes_to_the_room(tmp_path):
    n, i = judged_match(tmp_path, draw.FREE_FOR_ALL)
    for side, judge in enumerate(n.now["matches"][i]["judges"]):
        n.tap("vote", match=i, player=judge, side=side)
    assert n.now["matches"][i]["winner"] is None and "room decides" in n.now["said"]["text"]
    n.tap("won", match=i, side=2)
    assert n.now["matches"][i]["winner"] == 2


def test_the_answer_is_only_for_the_tablet(tonight):
    tonight.to_challenges()
    tonight.to_wave()
    tonight.tap("clock")
    state = tonight.now
    maths = next(g for g in state["challenges"] if g["name"] == "Mental Division")
    state["matches"][0]["game"] = maths
    tonight.conn.execute("UPDATE night SET state = ?", (json.dumps(state),))
    tonight.tap("spotlight", match=0)
    problem, answer = tonight.view["spot"]["show"], night.secret(tonight.conn, tonight.party)
    big, small = (int(x) for x in problem.split(" ÷ "))
    assert big == small * int(answer)
    assert tonight.view["spot"]["has_secret"] and "secret" not in json.dumps(tonight.view).replace("has_secret", "")
    tonight.tap("board")
    assert night.secret(tonight.conn, tonight.party) is None


def in_the_wave(state):
    return draw.players_in(state["matches"]) + [j for m in state["matches"] for j in m["judges"]]


def test_someone_missing_isnt_drawn_again_in_the_same_wave(tmp_path):
    """Two people in the kitchen: the first must not stand in for the second, or judge."""
    for seed in range(12):
        n = Night(tmp_path / f"{seed}.db", players=14, seed=seed)
        n.to_challenges()
        n.to_wave()
        missing = [match["sides"][0][0] for match in n.now["matches"][:2]]
        for i, player in enumerate(missing):
            n.tap("stand_in", match=i, player=player)
            assert not set(missing[:i + 1]) & set(in_the_wave(n.now))
        n.tap("undo")
        assert missing[1] in in_the_wave(n.now) and missing[0] not in in_the_wave(n.now)
        n.tap("stand_in", match=1, player=missing[1])
        n.tap("clock")
        n.settle()
        n.tap("next_wave")
        assert n.now["missing"] == []                        # back in for the next one


def test_a_top_scorer_who_went_home_is_still_in_the_final(tonight):
    tonight.to_teams()
    state = tonight.now
    state["results"] = [{"round": 1, "name": "Darts", "winners": [3], "players": [3, 4]}]
    state["players"][3]["home"] = True
    assert 3 in final.finalists(state)


def test_a_night_saved_before_an_update_still_opens(tonight):
    state = tonight.now
    del state["missing"], state["awards"]
    tonight.conn.execute("UPDATE night SET state = ?", (json.dumps(state),))
    tonight.to_challenges()
    tonight.to_wave()
    tonight.tap("stand_in", match=0, player=tonight.now["matches"][0]["sides"][0][0])
    assert tonight.view["awards"] == []


def test_the_spotlight_timer_stops_and_starts_over(tonight, monkeypatch):
    tonight.to_challenges()
    tonight.to_wave()
    tonight.tap("clock")
    state = tonight.now
    state["matches"][0]["game"] = next(g for g in state["challenges"] if g["name"] == "Penny Stack")
    tonight.conn.execute("UPDATE night SET state = ?", (json.dumps(state),))
    at = [1000.0]
    monkeypatch.setattr(clock, "now", lambda: at[0])
    tonight.tap("spotlight", match=0)
    spot = lambda: (tonight.view["spot"]["left"], tonight.view["spot"]["going"])
    assert spot() == (60, False)
    tonight.tap("timer"); at[0] += 20
    assert spot() == (40, True)
    tonight.tap("timer"); at[0] += 99
    assert spot() == (40, False)
    tonight.tap("timer"); at[0] += 41
    assert spot() == (0, True)
    tonight.tap("timer")
    assert spot() == (60, True)                          # it ran out: from the top


# Undo ---------------------------------------------------------------------------------------


def test_undo_takes_back_one_step_and_says_which(tonight):
    tonight.to_challenges()
    tonight.to_wave()
    tonight.tap("clock")
    i = next(i for i, m in enumerate(tonight.now["matches"]) if not m["judges"])
    before = tonight.now
    tonight.tap("won", match=i, side=0)
    assert tonight.view["undo"] == "a winner"
    tonight.tap("undo")
    after = tonight.now
    assert after["at"] > before["at"]                    # taps from before the undo are stale
    assert {**after, "at": 0, "said": None, "spin": None} == {**before, "at": 0, "said": None, "spin": None}


def test_undo_skips_what_only_changed_the_screen(tonight):
    tonight.to_challenges()
    tonight.to_wave()
    tonight.tap("clock")
    tonight.tap("spotlight", match=0)
    tonight.tap("undo")
    assert tonight.now["phase"] == "ready"


def test_undo_back_into_a_break_leaves_time_to_think(tonight):
    tonight.to_challenges()
    tonight.tap("undo")                                   # the end of the break
    assert tonight.now["phase"] == "rest" and tonight.view["left"] > 30


def test_nothing_to_undo(tmp_path):
    conn = connect(tmp_path / "gm.db")
    pid = party.current_party(conn)["id"]
    night.start_new(conn, pid, games_list.read_file(STARTER))
    with pytest.raises(party.ActionError):
        night.act(conn, pid, "undo")


# People coming and going ------------------------------------------------------------------------


def test_a_latecomer_joins_the_smaller_team_and_plays_from_the_next_round(tonight):
    tonight.to_teams()
    tonight.tap("start")
    tonight.tap("add_player", name="Max")
    late = 18
    assert late not in document.here(tonight.now) and tonight.now["players"][late]["team"] in (0, 1)
    tonight.play_group()
    assert document.scores(tonight.now)[late] == 0
    tonight.end_break()
    assert late in tonight.now["crews"][0] + tonight.now["crews"][1]


def test_sitting_out_lasts_one_round_and_going_home_keeps_the_points(tonight):
    tonight.to_teams()
    tonight.tap("start")
    tonight.play_group(side=0)
    winner, other = document.on_team(tonight.now, 0)[0], document.on_team(tonight.now, 0)[1]
    tonight.tap("go_home", player=winner)
    tonight.tap("skip_round", player=other)
    tonight.end_break()
    drawn = tonight.now["crews"][0] + tonight.now["crews"][1]
    assert winner not in drawn and other not in drawn and len(drawn) == 16
    assert document.scores(tonight.now)[winner] == 1
    tonight.to_wave(); tonight.tap("clock"); tonight.settle(); tonight.tap("next_wave")
    tonight.to_wave(); tonight.tap("clock"); tonight.settle(); tonight.tap("next_wave")
    tonight.end_break()
    assert other in document.here(tonight.now) and winner not in document.here(tonight.now)


def test_a_small_crowd_late_at_night_still_gets_a_round(tonight):
    tonight.to_teams()
    tonight.tap("start")
    tonight.play_group()
    for p in range(5, 18):
        tonight.tap("go_home", player=p)
    tonight.end_break()
    assert len(tonight.now["crews"][0]) == 5 and not tonight.now["crews"][1]
    tonight.to_wave(); tonight.tap("clock"); tonight.settle(); tonight.tap("next_wave")
    assert tonight.now["phase"] == "rest"                 # no second wave


def test_a_game_added_mid_party_can_be_drawn(tonight):
    tonight.tap("add_game", name="Spoon Balance", rule="Longest wins.", play=["1v1", "free-for-all"])
    refused(tonight, "add_game", "name_taken", name="spoon balance", play=["1v1"])
    refused(tonight, "add_game", "no_kind", name="Another", play=["5v5"])
    assert "Spoon Balance" in [g["name"] for g in tonight.view["challenges"]]


# Scores and the final ---------------------------------------------------------------------------------


def test_scores_are_hidden_near_the_end_from_every_screen(tonight):
    tonight.to_teams()
    tonight.tap("rounds", count=3)
    tonight.tap("start")
    tonight.play_group()
    assert not tonight.view["scores_hidden"] and tonight.view["players"][0]["points"] is not None
    tonight.end_break()
    assert tonight.view["scores_hidden"]
    assert {p["points"] for p in tonight.view["players"]} == {None}


@pytest.mark.parametrize("teams", [2, 3, 4])
def test_the_final_has_the_best_of_every_team(tmp_path, teams):
    n = Night(tmp_path / "gm.db", teams=teams)
    n.to_teams()
    state = n.now
    state["results"] = [{"round": 1, "name": "x", "winners": document.on_team(state, 0)}] * 5 \
        + [{"round": 2, "name": "y", "winners": [p]} for t in range(teams) for p in document.on_team(state, t)[:2]]
    chosen = final.finalists(state)
    assert sorted(chosen) == sorted(p for t in range(teams) for p in document.on_team(state, t)[:2])


def test_awards_are_counted_from_what_happened_and_dont_give_the_final_away(tonight):
    tonight.to_teams()
    state = tonight.now
    red = document.on_team(state, 1)
    a, b, c, d = red[:4]
    game = lambda number, winners, players, team=None: {"round": number, "name": "x", "winners": winners, "players": players, "team": team}
    state["results"] = [game(1, red, list(range(18)), 1), game(2, [a], [a, b]), game(3, red, list(range(18)), 1),
                        game(4, [b], [a, b])] + [game(n, [a], [a, c]) for n in (5, 6, 7)]
    state["judged"], state["stood_in"] = {str(b): 1, str(d): 3}, {str(c): 2}
    got = {x["name"]: x for x in final.awards(state)}
    assert (got["Team of the night"]["team"], got["Team of the night"]["why"]) == (1, "2 group games won")
    assert got["Longest winning streak"]["players"] == [a] and got["Longest winning streak"]["why"] == "3 wins in a row"
    assert got["Longest dry spell"]["players"] == [c]           # only rounds they played count
    assert got["Busiest judge"]["players"] == [d]
    assert got["Best stand-in"] == {"name": "Best stand-in", "why": "stood in twice", "players": [c], "team": None}
    state["judged"] = {str(p): 2 for p in red}                  # shared by a crowd: no award
    assert "Busiest judge" not in [x["name"] for x in final.awards(state)]


def test_a_night_with_nothing_to_hand_out_goes_straight_to_the_final(tonight):
    tonight.to_teams()
    tonight.tap("rounds", count=2)
    tonight.tap("start")
    tonight.tap("choose_group", name="Charades")
    tonight.tap("no_winner")
    tonight.end_break()
    for _ in range(2):
        tonight.to_wave(); tonight.tap("clock"); tonight.tap("next_wave")
    tonight.end_break()
    assert tonight.now["awards"] == [] and tonight.now["phase"] == "finalists"


# The whole thing ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("seed, players, teams", [(1, 18, 2), (2, 17, 3), (3, 13, 4), (4, 8, 2), (5, 11, 3), (6, 15, 2)])
def test_a_whole_party(tmp_path, seed, players, teams):
    """Ten rounds with things going wrong: latecomers, no-shows, vetoes, undos, restarts."""
    n, rng = Night(tmp_path / "gm.db", players, teams, seed), random.Random(seed)
    n.to_teams()
    n.tap("start")
    while True:
        number = n.now["round"]
        if document.is_group(number):
            n.play_group(side=rng.randrange(2))
        else:
            seen = []
            while n.now["phase"] == "call":
                n.tap("roll")
                if rng.random() < .3:
                    n.restart()                            # mid-draw: it's still there
                n.tap("drawn")
                if rng.random() < .5:
                    n.tap("veto", match=0)
                n.tap("names")
                n.tap("drawn")
                if rng.random() < .5:
                    n.tap("reroll", match=len(n.now["matches"]) - 1)
                seen += draw.players_in(n.now["matches"])
                n.tap("clock")
                n.settle(rng)
                if rng.random() < .5:
                    n.tap("undo")
                    n.settle(rng)
                playing = set(draw.players_in(n.now["matches"]))
                assert not playing & {j for m in n.now["matches"] for j in m["judges"]}
                n.tap("next_wave")
            assert sorted(seen) == sorted(document.here(n.now)), "someone played twice, or not at all"
        if rng.random() < .3 and len(n.now["players"]) < 20:
            n.tap("add_player", name=f"Late {number}")
        if rng.random() < .3:
            n.tap("skip_round", player=rng.randrange(players))
        json.dumps(n.view)
        n.end_break()
        if n.now["phase"] == "awards":
            assert all(len(a["players"]) <= final.AWARD_SHARED_MOST for a in n.view["awards"])
            n.tap("drawn")
        if n.now["phase"] == "finalists":
            break
    assert number == document.ROUNDS
    points = document.scores(n.now)
    assert sum(points.values()) == sum(len(r["winners"]) for r in n.now["results"])
    assert max(points.values()) <= document.ROUNDS
    assert {n.now["players"][f]["team"] for f in n.now["finalists"]} == set(range(teams))
    n.tap("drawn")
    n.tap("final_draw")
    n.tap("crown", player=n.now["finalists"][0])
    assert n.view["phase"] == "end" and not n.view["scores_hidden"]
