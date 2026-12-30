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
        self.count = teams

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

    def to_plan(self):
        self.tap("plan")
        self.tap("count_teams", count=self.count)

    def to_teams(self):
        if self.now["phase"] == "lobby":
            self.to_plan()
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

    def to_round(self):
        self.tap("roll")
        self.tap("drawn")
        self.tap("names")
        self.tap("drawn")

    def settle(self, rng=random.Random(2)):
        for i, m in self.on():
            while (m := self.now["matches"][i])["winner"] is None:
                side = rng.randrange(len(m["sides"]))
                waiting = [j for j in m["judges"] if draw.panel_votes(m) and str(j) not in m["votes"]]
                if waiting:
                    self.tap("vote", match=i, player=waiting[0], side=side)
                elif draw.panel_votes(m):
                    self.tap("count_votes", match=i)
                else:
                    self.tap("won", match=i, side=side)

    def on(self):
        """The half that's playing: (its number in the round, the match)."""
        return [(i, m) for i, m in enumerate(self.now["matches"]) if m["wave"] == self.now["wave"]]

    def play_half(self):
        self.tap("clock")
        self.settle()
        self.tap("next_wave")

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
    n.to_plan()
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
    tonight.to_plan()
    tonight.tap("captain", player=5)
    tonight.tap("remove_player", player=0)
    assert tonight.now["players"][0]["name"] == "Jordan"
    assert [tonight.now["players"][c]["name"] for c in tonight.now["captains"]] == ["Taylor"]   # still the same person


def test_too_few_players_cant_start(tmp_path):
    refused(Night(tmp_path / "gm.db", players=1), "plan", "too_few")
    n = Night(tmp_path / "three.db", players=2, teams=3)
    n.to_plan()
    refused(n, "captains", "too_few")
    refused(n, "deal_teams", "too_few")


# The plan -----------------------------------------------------------------------------------


@pytest.mark.parametrize("teams", [2, 3, 4])
def test_teams_at_random_come_out_even_and_have_no_captains(tmp_path, teams):
    n = Night(tmp_path / "gm.db", players=17, teams=teams)
    n.to_plan()
    n.tap("captain", player=3)
    n.tap("teams_by", name="random")
    n.tap("deal_teams")
    assert n.view["phase"] == "dealing" and sorted(n.view["dealt"]) == list(range(17))
    n.tap("drawn")
    sizes = [len(document.on_team(n.now, t)) for t in range(teams)]
    assert n.now["phase"] == "teams" and sum(sizes) == 17 and max(sizes) - min(sizes) <= 1 and not n.now["captains"]


def test_the_order_of_the_rounds(tonight):
    tonight.to_plan()
    tonight.tap("rounds", count=6)
    shown = lambda: "".join("G" if group else "c" for group in tonight.view["plan"])
    assert shown() == "GcGcGc"
    for name, order in (("challenges", "GccGcc"), ("groups", "GGcGGc"), ("only", "cccccc")):
        tonight.tap("cadence", name=name)
        assert shown() == order
    tonight.tap("flip_round", count=5)
    assert shown() == "ccccGc"
    tonight.tap("rounds", count=7)                        # the same order goes on
    assert shown() == "ccccGcc"
    tonight.tap("cadence", name="turns")                  # starts over
    assert shown() == "GcGcGcG"
    refused(tonight, "flip_round", "no_round", count=8)
    refused(tonight, "cadence", "bad_cadence", name="polka")


def test_a_night_needs_challenges_or_the_whole_room_is_in_the_final(tonight):
    tonight.to_plan()
    tonight.tap("rounds", count=2)
    refused(tonight, "cadence", "no_challenges", name="groups")
    refused(tonight, "flip_round", "no_challenges", count=2)


def test_the_opener_is_the_first_group_game_whenever_that_is(tonight):
    tonight.to_plan()
    tonight.tap("cadence", name="only")
    tonight.tap("flip_round", count=2)
    tonight.to_teams()
    tonight.tap("start")
    assert tonight.view["group_round"] is False
    tonight.to_round(); tonight.play_half(); tonight.play_half()
    tonight.end_break()
    tonight.tap("roll")
    assert tonight.now["pick"]["name"] == "Flip Cup"


def test_kinds_of_match_can_be_left_out(tmp_path):
    n = Night(tmp_path / "gm.db", players=18)
    n.to_plan()
    for kind in ("2v2", "3v3", "2v2v2", "free-for-all"):
        n.tap("kind", name=kind)
    refused(n, "kind", "no_kind", name="1v1")
    n.to_challenges()
    n.to_round()
    assert {m["kind"] for m in n.now["matches"]} == {"1v1"} and len(n.now["matches"]) == 9


@pytest.mark.parametrize("wanted", [["1v1"], ["2v2"], ["3v3"], ["1v1", "2v2"], ["free-for-all"], list(draw.KINDS)])
@pytest.mark.parametrize("players", [4, 6, 7, 11, 17, 18, 23, 24])
def test_everyone_plays_and_judges_whatever_is_left_out(wanted, players):
    games, rng = [g for g in games_list.read_file(STARTER) if not g["group"]], random.Random(players)
    first = draw.first_half(players, games, wanted)
    crews = [list(range(first)), list(range(first, players))]
    matches = draw.deal(crews, games, [], False, rng, wanted)
    for wave, crew in enumerate(crews):
        half = [m for m in matches if m["wave"] == wave]
        assert sorted(draw.players_in(half)) == crew
        draw.seat_judges(half, crews[1 - wave], {}, rng)
        judges = [j for m in half for j in m["judges"]]
        assert len(set(judges)) == len(judges) and set(judges) <= set(crews[1 - wave])
        assert len(judges) >= len(crews[1 - wave]) - 1 or not [m for m in half if not m["game"]["judged"]]
        assert all(len(m["judges"]) % 2 for m in half if draw.panel_votes(m)), "a panel that can split evenly"
    if wanted == ["1v1"]:
        assert sum(m["kind"] != "1v1" for m in matches) == players % 2      # odd one out: one match has three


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
    tonight.to_round()
    before = tonight.now["matches"]
    tonight.tap("reroll", match=0)
    after = tonight.now["matches"]
    assert after[0]["sides"] == before[0]["sides"] and after[0]["game"]["name"] != before[0]["game"]["name"]
    assert [m["judges"] for m in after] == [m["judges"] for m in before]
    refused(tonight, "reroll", "rerolled", match=0)


def test_a_stand_in_takes_the_place_and_the_point(tonight):
    tonight.to_challenges()
    tonight.to_round()
    gone = tonight.now["matches"][0]["sides"][0][0]
    tonight.tap("stand_in", match=0, player=gone)
    playing = draw.players_in(document.on_now(tonight.now))
    new = tonight.now["spin"]["player"]
    assert gone not in playing and playing.count(new) == 1
    assert all(new not in m["judges"] for m in document.on_now(tonight.now))
    later = next(i for i, m in enumerate(tonight.now["matches"]) if m["wave"] == 1)
    refused(tonight, "stand_in", "not_now", match=later, player=tonight.now["matches"][later]["sides"][0][0])
    refused(tonight, "stand_in", "not_playing", match=0, player=gone)


def judged_match(tmp_path, kind=None):
    for seed in range(200):
        n = Night(tmp_path / f"{seed}.db", seed=seed)
        n.to_challenges()
        n.to_round()
        for i, m in n.on():
            if draw.panel_votes(m) and len(m["judges"]) == 3 and (kind is None or m["kind"] == kind):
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
    refused(n, "count_votes", "not_yet", match=i)
    n.tap("vote", match=i, player=c, side=1)
    assert n.now["matches"][i]["winner"] is None and night.being_counted(n.conn, n.party) == [i]
    n.tap("count_votes", match=i)
    assert n.now["matches"][i]["winner"] == 1 and night.being_counted(n.conn, n.party) == []
    names = n.view["players"]
    assert [(v["judge"], v["side"]) for v in night.ballots(n.conn, n.party)[0]["votes"]] == [
        (names[j]["name"], " & ".join(names[p]["name"] for p in m["sides"][side])) for j, side in ((a, 1), (b, 0), (c, 1))]
    assert "ballots" not in n.view                                       # only for whoever asks on the tablet
    n.tap("undo")                                                        # the announcement goes with the last vote
    assert night.ballots(n.conn, n.party) == []
    assert n.view["matches"][i]["voted"] == [a, b] and n.view["matches"][i]["winner"] is None
    n.tap("vote", match=i, player=c, side=1)
    n.tap("count_votes", match=i)
    assert "2" not in n.now["said"]["text"].split()                      # who won, never the count


def test_moving_on_before_the_announcement_still_counts_the_votes(tmp_path):
    n, i = judged_match(tmp_path)
    for judge in n.now["matches"][i]["judges"]:
        n.tap("vote", match=i, player=judge, side=0)
    n.tap("next_wave")
    assert n.now["matches"][i]["winner"] == 0
    n.play_half()
    n.end_break()                                                        # the next round clears the matches
    assert len(night.ballots(n.conn, n.party)[-1]["votes"]) == 3         # but not who voted for whom


def test_a_vote_each_goes_to_the_room(tmp_path):
    n, i = judged_match(tmp_path, draw.FREE_FOR_ALL)
    for side, judge in enumerate(n.now["matches"][i]["judges"]):
        n.tap("vote", match=i, player=judge, side=side)
    n.tap("count_votes", match=i)
    assert n.now["matches"][i]["winner"] is None and "room decides" in n.now["said"]["text"]
    n.tap("won", match=i, side=2)
    assert n.now["matches"][i]["winner"] == 2


def test_a_missing_judge_is_replaced_or_the_vote_goes_on_without_them(tmp_path):
    n, i = judged_match(tmp_path)
    a, b, c = n.now["matches"][i]["judges"]
    n.tap("vote", match=i, player=a, side=0)
    n.tap("vote", match=i, player=b, side=0)
    n.tap("stand_in", match=i, player=c)
    m = n.now["matches"][i]
    assert c not in m["judges"] and m["winner"] is None
    if draw.panel_votes(m):                                    # someone else took the seat, and hasn't voted
        assert len(m["judges"]) == 3 and len(m["votes"]) == 2
        n.tap("vote", match=i, player=m["judges"][2], side=1)
        n.tap("count_votes", match=i)
    else:                                                      # two aren't a panel: anyone taps
        assert m["votes"] == {}
        n.tap("won", match=i, side=0)
    assert n.now["matches"][i]["winner"] == 0


def test_the_whole_round_is_dealt_at_once_and_everyone_trades_places(tonight):
    tonight.to_challenges()
    tonight.to_round()
    dealt = [(m["game"]["name"], m["sides"], m["judges"]) for m in tonight.view["matches"]]
    first, second = ([m for m in tonight.now["matches"] if m["wave"] == wave] for wave in (0, 1))
    assert sorted(draw.players_in(first) + draw.players_in(second)) == list(range(18))
    for playing, judging in ((first, second), (second, first)):
        assert {j for m in judging for j in m["judges"]} <= set(draw.players_in(playing))
    tonight.play_half()
    assert tonight.now["phase"] == "ready" and tonight.now["wave"] == 1
    assert [(m["game"]["name"], m["sides"], m["judges"]) for m in tonight.view["matches"]] == dealt
    refused(tonight, "reroll", "not_now", match=0)
    tonight.play_half()
    assert tonight.now["phase"] == "rest"


def test_the_answer_is_only_for_the_tablet(tonight):
    tonight.to_challenges()
    tonight.to_round()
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


def in_this_half(state):
    return draw.players_in(document.on_now(state)) + [j for m in document.on_now(state) for j in m["judges"]]


def test_someone_missing_isnt_drawn_again_in_the_same_half(tmp_path):
    """Two people in the kitchen: the first must not stand in for the second, or judge."""
    for seed in range(12):
        n = Night(tmp_path / f"{seed}.db", players=14, seed=seed)
        n.to_challenges()
        n.to_round()
        missing = [match["sides"][0][0] for _, match in n.on()[:2]]
        if len(missing) < 2:
            continue
        for i, player in enumerate(missing):
            n.tap("stand_in", match=i, player=player)
            assert not set(missing[:i + 1]) & set(in_this_half(n.now))
        n.tap("undo")
        assert missing[1] in in_this_half(n.now) and missing[0] not in in_this_half(n.now)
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
    tonight.to_round()
    tonight.tap("stand_in", match=0, player=tonight.now["matches"][0]["sides"][0][0])
    assert tonight.view["awards"] == []


def test_the_spotlight_timer_stops_and_starts_over(tonight, monkeypatch):
    tonight.to_challenges()
    tonight.to_round()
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
    tonight.to_round()
    tonight.tap("clock")
    i = next(i for i, m in tonight.on() if not draw.panel_votes(m))
    before = tonight.now
    tonight.tap("won", match=i, side=0)
    assert tonight.view["undo"] == "a winner"
    tonight.tap("undo")
    after = tonight.now
    assert after["at"] > before["at"]                    # taps from before the undo are stale
    assert {**after, "at": 0, "said": None, "spin": None} == {**before, "at": 0, "said": None, "spin": None}


def test_undo_skips_what_only_changed_the_screen(tonight):
    tonight.to_challenges()
    tonight.to_round()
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
    tonight.to_round(); tonight.play_half(); tonight.play_half()
    tonight.end_break()
    assert other in document.here(tonight.now) and winner not in document.here(tonight.now)


def test_a_small_crowd_late_at_night_still_gets_a_round(tonight):
    tonight.to_teams()
    tonight.tap("start")
    tonight.play_group()
    for p in range(3, 18):
        tonight.tap("go_home", player=p)
    tonight.end_break()
    assert len(tonight.now["crews"][0]) == 3 and not tonight.now["crews"][1]
    tonight.to_round(); tonight.play_half()
    assert tonight.now["phase"] == "rest"                 # no second half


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
    for result, judges in zip(state["results"], ([], [b, d], [d], [d])):
        result["judges"] = judges
    state["stood_in"] = {str(c): 2}
    got = {x["name"]: x for x in final.awards(state)}
    assert (got["Team of the night"]["team"], got["Team of the night"]["why"]) == (1, "2 group games won")
    assert got["Longest winning streak"]["players"] == [a] and got["Longest winning streak"]["why"] == "3 wins in a row"
    assert got["Longest dry spell"]["players"] == [c]           # only rounds they played count
    assert got["Busiest judge"]["players"] == [d]
    assert got["Best stand-in"] == {"name": "Best stand-in", "why": "stood in twice", "players": [c], "team": None}
    for result in state["results"]:                            # shared by a crowd: no award
        result["judges"] = red
    assert "Busiest judge" not in [x["name"] for x in final.awards(state)]


def test_a_night_with_nothing_to_hand_out_goes_straight_to_the_final(tonight):
    tonight.to_teams()
    tonight.tap("rounds", count=2)
    tonight.tap("start")
    tonight.tap("choose_group", name="Charades")
    tonight.tap("no_winner")
    tonight.end_break()
    tonight.to_round()
    for _ in range(2):
        tonight.tap("clock"); tonight.tap("next_wave")
    tonight.end_break()
    assert tonight.now["awards"] == [] and tonight.now["phase"] == "finalists"


@pytest.mark.parametrize("players", [2, 3, 4, 5])
def test_a_night_for_a_handful(tmp_path, players):
    n = Night(tmp_path / "gm.db", players=players)
    n.to_plan()
    n.tap("captains")
    n.tap("drawn")
    assert n.now["phase"] == ("teams" if players == 2 else "draft")     # both are captains
    if players > 2:
        n.tap("draft_rest")
    n.tap("rounds", count=2)
    n.tap("start")
    n.play_group()
    n.tap("skip_round", player=0)
    n.end_break()
    n.to_round()
    assert len(draw.players_in(n.now["matches"])) == max(2, players - 1)   # with two, nobody can sit out
    while n.now["phase"] == "ready":
        n.play_half()
    n.end_break()
    while n.now["phase"] in ("awards", "finalists"):
        n.tap("drawn")
    n.tap("final_draw")
    n.tap("crown", player=n.now["finalists"][0])
    assert n.view["phase"] == "end"


# The whole thing ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("seed, players, teams", [(1, 18, 2), (2, 17, 3), (3, 13, 4), (4, 8, 2), (5, 11, 3), (6, 15, 2)])
def test_a_whole_party(tmp_path, seed, players, teams):
    """Ten rounds with things going wrong: latecomers, no-shows, vetoes, undos, restarts."""
    n, rng = Night(tmp_path / "gm.db", players, teams, seed), random.Random(seed)
    n.to_teams()
    n.tap("start")
    while True:
        number = n.now["round"]
        if document.is_group(n.now, number):
            n.play_group(side=rng.randrange(2))
        else:
            n.tap("roll")
            if rng.random() < .3:
                n.restart()                                # mid-draw: it's still there
            n.tap("drawn")
            if rng.random() < .5:
                n.tap("veto", match=0)
            n.tap("names")
            n.tap("drawn")
            seen = draw.players_in(n.now["matches"])
            assert sorted(seen) == sorted(document.here(n.now)), "someone plays twice, or not at all"
            while n.now["phase"] == "ready":
                if rng.random() < .5:
                    n.tap("reroll", match=n.on()[-1][0])
                n.tap("clock")
                n.settle(rng)
                if rng.random() < .5:
                    n.tap("undo")
                    n.settle(rng)
                half = document.on_now(n.now)
                assert not set(draw.players_in(half)) & {j for m in half for j in m["judges"]}
                n.tap("next_wave")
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
