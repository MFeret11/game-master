"""The shelf: the draw, the rivals, what a tap does, and the games file."""

import random
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from gamemaster import clock, party, shelf
from gamemaster.app import create_app
from gamemaster.db import connect
from gamemaster.shelf import draw, games, tonight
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


# The box ------------------------------------------------------------------------------------


def test_a_whole_room_game_comes_with_its_box_and_leaves_the_shelf_once_played(evening):
    now = evening.tap("draw_room")
    name = now["held"]
    assert now["draw"]["games"] == [{"name": name, "size": "room"}]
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


def test_the_shelf_is_what_the_pages_are_told(evening):
    """static/shared/types.d.ts, held against a whole evening."""
    check(evening.now, "Shelf")
    for action, args in (("rivals", {"player": evening.id("Sam"), "other": evening.id("Alex")}), ("split_teams", {}), ("draw_room", {}),
                         ("swap", {"game": None}), ("start_clock", {}), ("played", {}), ("draw_split", {"judges": False}), ("played", {}),
                         ("draw_finale", {}), ("put_back", {}), ("pick_up", {"game": "Peril"}), ("play", {}), ("undo", {})):
        if action == "swap":
            args = {"game": evening.now["held"]}
        if action == "start_clock" and not next(g["seconds"] for g in GAMES if g["name"] == evening.now["held"]):
            continue
        check(evening.tap(action, **args), "Shelf")
