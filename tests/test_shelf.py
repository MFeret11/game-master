"""The shelf: the draw, the rivals, what a tap does, and the games file."""

import random
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from gamemaster import clock, party, shelf
from gamemaster.app import create_app
from gamemaster.db import connect
from gamemaster.shelf import draw, games, teams, tonight
from test_types import check

STARTER = Path(__file__).resolve().parent.parent / "games" / "shelf.yaml"
GAMES = games.read_file(STARTER)
NAMES = ["Sam", "Jordan", "Alex", "Casey", "Morgan", "Taylor", "Riley", "Drew", "Quinn"]


class Evening:
    def __init__(self, path, people=0):
        tonight.rng.seed(3)
        self.conn, self.games = connect(path), GAMES
        self.party = party.current_party(self.conn)["id"]
        for name in NAMES[:people]:
            self.tap("add_player", name=name)

    def tap(self, action, **args):
        shelf.act(self.conn, self.party, self.games, action, **args)
        return self.now

    @property
    def now(self):
        return shelf.view(self.conn, self.party, self.games)

    def id(self, name):
        return next(p["id"] for p in self.now["players"] if p["name"] == name)

    def team(self, color):
        return {p["name"] for p in self.now["players"] if p["team"] == color}


@pytest.fixture
def evening(tmp_path):
    return Evening(tmp_path / "gm.db", people=9)


# The draw ------------------------------------------------------------------------------


@pytest.mark.parametrize("per_side", range(1, 21))
def test_a_split_round_uses_the_whole_team_in_an_odd_number_of_different_games(per_side):
    for seed in range(20):
        out = draw.split(GAMES, per_side, random.Random(seed), gone=set())
        names = [g["name"] for g in out]
        assert len(out) % 2 == 1 and len(set(names)) == len(names)
        assert sum(int(g["size"][0]) for g in out) == per_side
        for g in out:
            game = next(x for x in GAMES if x["name"] == g["name"])
            assert g["size"] in game["who"] and not game["finale"]


def test_a_round_without_judges_has_no_judged_games():
    judged = {g["name"] for g in GAMES if g["judged"]}
    for seed in range(50):
        assert not judged & {g["name"] for g in draw.split(GAMES, 7, random.Random(seed), gone=set(), judges=False)}


def test_it_finds_the_only_way_to_give_every_match_a_game():
    def game(name, *who):
        return games.check({"name": name, "who": list(who)})
    # Three 1v1s need three games; "Both" has to be one of them, though a 2v2 might want it too.
    few = [game("A", "1v1"), game("B", "1v1"), game("Both", "1v1", "2v2")]
    for seed in range(20):
        assert {g["name"] for g in draw.split(few, 3, random.Random(seed), gone=set())} == {"A", "B", "Both"}
    with pytest.raises(draw.NoGame, match="3 on a side"):
        draw.split(few[:2], 3, random.Random(1), gone=set())


def test_a_whole_season_fits_on_the_starter_shelf(evening):
    """Seven rounds, nine a side, then a finale of five games: nothing drawn twice."""
    evening.tap("split_teams")
    for number in range(7):
        evening.tap("draw_split", per_side=9) if number % 2 else evening.tap("draw_room")
        evening.tap("played")
    for _ in range(5):
        choices = evening.tap("draw_finale")["draw"]["games"]
        evening.tap("pick_up", game=choices[0]["name"])
        evening.tap("played")
    assert len(evening.now["played"]) == len(set(evening.now["played"]))


# Find Your Rival --------------------------------------------------------------------------


def test_rivals_end_up_on_opposite_teams_and_the_sizes_are_even(evening):
    for one, other in (("Sam", "Jordan"), ("Alex", "Casey"), ("Morgan", "Taylor")):
        evening.tap("rivals", player=evening.id(one), other=evening.id(other))
    seen = set()
    for _ in range(12):
        evening.tap("split_teams")
        red, blue = evening.team("red"), evening.team("blue")
        assert abs(len(red) - len(blue)) == 1 and len(red | blue) == 9
        for pair in ({"Sam", "Jordan"}, {"Alex", "Casey"}, {"Morgan", "Taylor"}):
            assert len(pair & red) == 1
        seen.add("Sam" in red)
    assert seen == {True, False}       # at random
    order = evening.now["reveal"]["order"]
    assert [len(turn) for turn in order] == [2, 2, 2, 1, 1, 1]


def test_a_new_rival_replaces_the_old_one(evening):
    sam, jordan, alex = map(evening.id, ("Sam", "Jordan", "Alex"))
    evening.tap("rivals", player=sam, other=jordan)
    players = {p["id"]: p for p in evening.tap("rivals", player=alex, other=sam)["players"]}
    assert players[sam]["rival"] == alex and players[alex]["rival"] == sam and players[jordan]["rival"] is None
    assert all(p["rival"] is None for p in evening.tap("remove_player", player=sam)["players"])
    with pytest.raises(party.ActionError):
        evening.tap("rivals", player=alex, other=alex)


def test_two_who_come_late_together_are_split_up(evening):
    evening.tap("split_teams")         # nine: one team is a person short
    evening.tap("add_player", name="Robin")
    evening.tap("add_player", name="Jamie")
    evening.tap("add_player", name="Pat")
    assert ("Jamie" in evening.team("red")) != ("Pat" in evening.team("red"))
    assert len(evening.team("red")) == len(evening.team("blue"))


def test_names(evening):
    for bad in ("sam", "", "Someone With A Long Name"):
        with pytest.raises(party.ActionError):
            evening.tap("add_player", name=bad)


# Who plays whom ---------------------------------------------------------------------------


def sides(match):
    return set(match["red"]), set(match["blue"])


def test_a_split_round_matches_everyone_up_and_rivals_only_make_the_teams(evening):
    pairs = [("Sam", "Jordan"), ("Alex", "Casey"), ("Morgan", "Taylor")]
    for one, other in pairs:
        evening.tap("rivals", player=evening.id(one), other=evening.id(other))
    evening.tap("split_teams")                                         # nine: five against four
    everyone = {p["id"] for p in evening.now["players"]}
    teams = {color: {p["id"] for p in evening.now["players"] if p["team"] == color} for color in ("red", "blue")}
    for _ in range(30):
        matches = evening.tap("draw_split")["draw"]["games"]
        for match in matches:
            red, blue = sides(match)
            assert len(red) == len(blue) == int(match["size"][0])      # and nobody is in it twice
            assert red <= teams["red"] and blue <= teams["blue"]
        assert everyone == {p for m in matches for p in m["red"] + m["blue"]}
        for pair in pairs:
            ids = {evening.id(name) for name in pair}
            assert len(matches) == 1 or not any(ids <= red | blue for red, blue in map(sides, matches))


def test_everyone_faces_someone_new_each_round():
    seen, rng = [], random.Random(5)
    people = [{"id": f"{c}{i}", "name": f"{c}{i}", "rival": None, "team": c} for c in ("red", "blue") for i in range(5)]
    evening = {**tonight.fresh(), "players": people}
    for _ in range(3):
        for match in teams.matchups(evening, [1] * 5, rng):
            seen += teams.faced(match)
            evening["met"] += [list(pair) for pair in teams.faced(match)]
    assert len(seen) == len(set(seen)) == 15


def test_a_different_person_plays_twice_each_round(evening):
    evening.tap("split_teams")
    few = min((evening.team("red"), evening.team("blue")), key=len)
    for _ in range(len(few)):
        evening.tap("draw_split")
        evening.tap("put_back")                                        # not played, so it doesn't count
        evening.tap("draw_split")
        evening.tap("played")
        for name in evening.now["played"]:
            evening.tap("play_again", game=name)
    assert sorted(evening.now["twice"]) == sorted(evening.id(name) for name in few)


@pytest.mark.parametrize("red, blue", [(1, 1), (1, 6), (2, 7), (3, 11), (20, 20)])
def test_very_uneven_teams_still_get_a_round(tmp_path, red, blue):
    evening = {**tonight.fresh(), "players": [{"id": f"{c}{i}", "name": f"{c}{i}", "rival": None, "team": c}
                                              for c, many in (("red", red), ("blue", blue)) for i in range(many)]}
    tonight.draw_split(evening, GAMES)
    matches = evening["draw"]["games"]
    assert {p for m in matches for p in m["red"] + m["blue"]} == {p["id"] for p in evening["players"]}
    assert all(m["red"] and m["blue"] and len(set(m["red"])) == len(m["red"]) for m in matches)


def test_without_teams_or_for_another_number_the_room_decides_who_plays(evening):
    assert all(m["red"] == m["blue"] == [] for m in evening.tap("draw_split", per_side=4)["draw"]["games"])
    evening.tap("put_back")
    evening.tap("split_teams")
    assert all(m["red"] == m["blue"] == [] for m in evening.tap("draw_split", per_side=3)["draw"]["games"])


def test_the_people_stay_when_a_game_is_swapped_and_leave_when_they_go_home(evening):
    evening.tap("split_teams")
    before = evening.tap("draw_split")["draw"]["games"][0]
    after = evening.tap("swap", game=before["name"])["draw"]["games"][0]
    assert after["name"] != before["name"] and sides(after) == sides(before)
    gone = after["red"][0]
    assert not any(gone in m["red"] + m["blue"] for m in evening.tap("remove_player", player=gone)["draw"]["games"])
    assert not any(m["red"] or m["blue"] for m in evening.tap("split_teams")["draw"]["games"])


# Keeping score, for those who want to ----------------------------------------------------------


def test_nothing_needs_the_score(evening):
    evening.tap("split_teams")
    for action in ("draw_room", "draw_split") * 2:
        evening.tap(action)
        evening.tap("played")
    assert evening.now["score"] == {"red": 0, "blue": 0} and evening.now["wins"] == []


def test_a_round_can_be_written_down_with_the_tap_that_ends_it(evening):
    evening.tap("split_teams")
    evening.tap("draw_room")
    assert evening.tap("played", won="blue")["score"] == {"red": 0, "blue": 1}
    assert evening.tap("undo")["score"] == {"red": 0, "blue": 0}
    assert evening.tap("set_score", red=3, blue=-1)["score"] == {"red": 3, "blue": 0}
    evening.tap("draw_finale")
    evening.tap("pick_up", game=evening.now["draw"]["games"][0]["name"])
    with pytest.raises(party.ActionError):
        evening.tap("played", won="red")


def test_a_team_win_and_a_match_of_your_own_are_a_point_each(evening):
    evening.tap("split_teams")
    evening.tap("draw_room")
    evening.tap("played", won="red")
    match = evening.tap("draw_split")["draw"]["games"][0]
    evening.tap("match_won", game=match["name"], team="blue")
    points = evening.tap("played", won="red")["points"]
    for player in evening.now["players"]:
        assert points[player["id"]] == (2 if player["team"] == "red" else 0) + (player["id"] in match["blue"])


def test_the_first_team_to_four_wins_the_season(evening):
    evening.tap("split_teams")
    assert evening.tap("set_score", red=3, blue=3)["season_won"] is None
    evening.tap("draw_room")
    assert evening.tap("played", won="blue")["season_won"] == "blue"
    assert evening.tap("draw_room")["held"]                            # and nothing stops them from playing on


def test_only_the_matches_someone_tapped_are_written_down(evening):
    evening.tap("split_teams")
    first, *others = evening.tap("draw_split")["draw"]["games"]
    for bad in ("name", "green", ""):
        with pytest.raises(party.ActionError):
            evening.tap("match_won", game=first["name"], team=bad)
    evening.tap("match_won", game=first["name"], team="red")
    evening.tap("match_won", game=others[0]["name"], team="blue")
    assert evening.tap("match_won", game=others[0]["name"], team="blue")["draw"]["games"][1]["won"] is None   # never mind
    assert evening.tap("played")["wins"] == [{"winners": first["red"], "losers": first["blue"]}]
    evening.tap("draw_split")
    name = evening.now["draw"]["games"][0]["name"]
    evening.tap("match_won", game=name, team="red")
    assert evening.tap("swap", game=name)["draw"]["games"][0]["won"] is None                                  # another game, not played yet


def test_the_show_can_be_skipped(evening):
    evening.tap("split_teams")
    assert evening.tap("skip_show")["reveal"]["start"] == 0
    evening.tap("draw_split")
    assert evening.now["draw"]["seconds"] > tonight.DRAW_SECONDS
    assert evening.tap("skip_show")["draw"]["seconds"] == 0


# The box ------------------------------------------------------------------------------------


def test_a_whole_room_game_comes_with_its_box_and_leaves_the_shelf_once_played(evening):
    now = evening.tap("draw_room")
    name = now["held"]
    assert now["draw"]["games"] == [{"name": name, "size": "room", "red": [], "blue": [], "won": None}]
    now = evening.tap("played")
    assert now["played"] == [name] and now["draw"] is now["held"] is None
    assert evening.tap("undo")["held"] == name
    assert evening.tap("put_back")["played"] == []


def test_put_back_goes_to_the_other_games_first(evening):
    out = evening.tap("draw_finale")["draw"]["games"]
    assert len(out) == 3
    with pytest.raises(party.ActionError, match="Which one"):
        evening.tap("played")
    evening.tap("pick_up", game=out[1]["name"])
    now = evening.tap("put_back")
    assert now["held"] is None and now["draw"]["games"] == out
    evening.tap("pick_up", game=out[2]["name"])
    assert evening.tap("played")["played"] == [out[2]["name"]]     # the other two can come up again


def test_swap_keeps_the_size_and_the_other_games(evening):
    before = evening.tap("draw_split", per_side=5)["draw"]["games"]
    after = evening.tap("swap", game=before[0]["name"])["draw"]["games"]
    assert after[0]["name"] != before[0]["name"] and after[0]["size"] == before[0]["size"] and after[1:] == before[1:]


def test_swap_goes_through_everything_before_it_repeats(evening):
    evening.tap("draw_room")
    room = len(draw.pool(GAMES, "room", gone=set()))
    seen = [evening.now["held"]]
    for _ in range(room - 1):
        seen.append(evening.tap("swap", game=seen[-1])["held"])
    assert len(set(seen)) == room
    assert evening.tap("swap", game=seen[-1])["held"] in seen


def test_the_timer(evening, monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: 1000.0)
    evening.tap("pick_up", game="Penny Stack")
    now = evening.tap("start_clock")
    assert now["clock"] == 1060 and now["lid"]
    assert evening.tap("turn_lid", on=False)["clock"] is None
    evening.tap("put_back")
    evening.tap("pick_up", game="Coin Flip")
    with pytest.raises(party.ActionError, match="no timer"):
        evening.tap("start_clock")


def test_picked_games_are_drawn_first(evening):
    room = [g["name"] for g in draw.pool(GAMES, "room", gone=set())]
    for name in room[2:4]:
        evening.tap("pick", game=name)
    drawn = []
    for _ in range(3):
        drawn.append(evening.tap("draw_room")["held"])
        evening.tap("played")
    assert set(drawn[:2]) == set(room[2:4]) and drawn[2] not in room[2:4]       # then the rest
    evening.tap("split_teams")
    small = [g["name"] for g in draw.pool(GAMES, "1v1", gone=set())]
    evening.tap("pick", game=small[7])
    evening.tap("pick", game=small[7], on=False)
    assert small[7] not in evening.now["picked"]


def test_a_picked_game_is_on_the_shelf_and_one_left_off_isnt_picked(evening):
    evening.tap("leave_off", game="Flip Cup")
    now = evening.tap("pick", game="Flip Cup")
    assert now["picked"] == ["Flip Cup"] and now["off"] == []
    now = evening.tap("leave_off", game="Flip Cup")
    assert now["picked"] == [] and now["off"] == ["Flip Cup"]


def test_the_playoffs_fall_back_on_other_one_on_ones(evening):
    """Their own games first. When those run out, any 1v1 that doesn't need a judge."""
    few = [games.check({"name": "Kept", "who": ["1v1"], "finale": True}), games.check({"name": "Plain", "who": ["1v1"]}),
           games.check({"name": "Judged", "who": ["1v1"], "judged": True}), games.check({"name": "Room", "who": ["room"]})]
    assert [g["name"] for g in draw.finale(few, random.Random(1), gone=set())] == ["Kept", "Plain"]
    with pytest.raises(draw.NoGame, match="playoff"):
        draw.finale(few, random.Random(1), gone={"Kept", "Plain"})


def test_left_off_tonight(evening):
    room = [g["name"] for g in draw.pool(GAMES, "room", gone=set())]
    for name in room[1:]:
        evening.tap("leave_off", game=name)
    assert evening.now["left"]["room"] == 1
    assert evening.tap("draw_room")["held"] == room[0]
    evening.tap("played")
    with pytest.raises(party.ActionError, match="whole-room"):
        evening.tap("draw_room")
    now = evening.tap("new_evening")
    assert now["played"] == [] and now["players"] == [] and len(now["off"]) == len(room) - 1


def test_a_second_tap_on_the_same_step_is_refused(evening):
    at = evening.now["at"]
    evening.tap("draw_room", at=at)
    with pytest.raises(party.ActionError) as err:
        evening.tap("draw_room", at=at)
    assert err.value.code == "moved_on"


def test_nothing_out_nothing_to_do(evening):
    for action in ("played", "put_back", "turn_lid", "start_clock", "play"):
        with pytest.raises(party.ActionError):
            evening.tap(action)


# The games file, and the pages -----------------------------------------------------------------


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        client.data = tmp_path
        yield client


def say(client, action, **args):
    return client.post("/api/shelf", json={"action": action, **args})


def test_a_new_game_is_saved_to_our_own_file_only(client):
    before = STARTER.read_text()
    game = {"name": "  Egg   Drop ", "rule": "Highest drop wins.", "who": ["2v2", "1v1"], "needs": ["1 egg each", " "]}
    assert client.post("/api/shelf/game", json={"game": game}).status_code == 200
    assert STARTER.read_text() == before
    saved = games.read_file(client.data / "shelf.yaml")
    assert len(saved) == len(GAMES) + 1 and saved[:-1] == GAMES
    assert saved[-1]["name"] == "Egg Drop" and saved[-1]["who"] == ["1v1", "2v2"] and saved[-1]["needs"] == ["1 egg each"]
    again = client.post("/api/shelf/game", json={"game": {**game, "name": "egg drop"}})
    assert again.status_code == 409 and "already" in again.json()["message"]
    nobody = client.post("/api/shelf/game", json={"game": {"name": "Solo", "who": []}})
    assert nobody.json()["message"] == "Who can play it? Pick at least one."


def test_a_renamed_or_removed_game_changes_in_the_evening_too(client):
    state = client.app.state.server.state
    say(client, "leave_off", game="Coin Flip")
    say(client, "pick_up", game="Flip Cup")
    flip = next(g for g in GAMES if g["name"] == "Flip Cup")
    client.post("/api/shelf/game", json={"game": {**flip, "name": "Flip the Cup"}, "old_name": "Flip Cup"})
    assert state()["shelf"]["held"] == "Flip the Cup"
    client.post("/api/shelf/game/remove", json={"name": "Flip the Cup"})
    client.post("/api/shelf/game/remove", json={"name": "Coin Flip"})
    assert state()["shelf"]["held"] is None and state()["shelf"]["off"] == []
    say(client, "undo")                # the box that was out has left the list
    assert state()["shelf"]["draw"] is None


def test_a_mistake_in_the_file_keeps_the_last_good_list(client):
    path = client.data / "shelf.yaml"
    path.write_text("- name: Broken\n  who: [everyone]\n")
    now = client.app.state.server.state()["shelf"]
    assert "Broken" in now["problem"] and now["games"] == GAMES   # nothing good was read before it: the starter
    assert client.post("/api/shelf/game", json={"game": {"name": "X", "who": ["1v1"]}}).status_code == 409
    assert "everyone" in path.read_text()                          # and it wasn't written over


def test_our_own_game_gets_the_tv_until_the_shelf_is_opened_again(client):
    state = client.app.state.server.state
    say(client, "pick_up", game="Peril")
    assert say(client, "play").status_code == 200 and state()["shelf"]["playing"] == "peril"
    assert client.get("/shelf").status_code == 200
    assert state()["shelf"]["playing"] is None and state()["shelf"]["held"] == "Peril"
    assert client.get("/host").status_code == 200
    assert "undo" not in (state()["shelf"]["undo"] or "")


def test_the_score_gets_through_from_a_page(client):
    shelf_now = lambda: client.app.state.server.state()["shelf"]                       # noqa: E731
    for name in NAMES[:2]:
        say(client, "add_player", name=name)
    say(client, "split_teams")
    say(client, "draw_split")
    game = shelf_now()["draw"]["games"][0]["name"]
    assert say(client, "match_won", game=game, team="red").status_code == 200 and shelf_now()["draw"]["games"][0]["won"] == "red"
    say(client, "played", won="red")
    say(client, "set_score", red=2, blue=1)
    assert shelf_now()["score"] == {"red": 2, "blue": 1} and len(shelf_now()["wins"]) == 1


def test_the_shelf_is_what_the_pages_are_told(evening):
    """static/shared/types.d.ts, held against a whole evening."""
    check(evening.now, "Shelf")
    for action, args in (("rivals", {"player": evening.id("Sam"), "other": evening.id("Alex")}), ("pick", {"game": "Flip Cup"}), ("split_teams", {}), ("draw_room", {}),
                         ("swap", {"game": None}), ("start_clock", {}), ("played", {"won": "red"}), ("draw_split", {"judges": False}),
                         ("match_won", {"team": "blue"}), ("played", {}),
                         ("draw_finale", {}), ("put_back", {}), ("pick_up", {"game": "Peril"}), ("play", {}), ("undo", {})):
        if action == "swap":
            args = {"game": evening.now["held"]}
        if action == "match_won":
            args["game"] = evening.now["draw"]["games"][0]["name"]
        if action == "start_clock" and not next(g["seconds"] for g in GAMES if g["name"] == evening.now["held"]):
            continue
        check(evening.tap(action, **args), "Shelf")
