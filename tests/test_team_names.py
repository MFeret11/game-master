"""Team names that follow the players from one game to the other (team_names.py)."""

from gamemaster import peril, survey, team_names
from test_peril import data_dir, game  # noqa: F401  (fixtures)


def names(module, conn, party_id):
    return [t["name"] for t in module.view(conn, party_id)["teams"]]


def test_two_teams_keep_their_names_in_the_other_game(game):
    conn, db, party_id = game
    peril.new_game(conn, db, party_id)
    peril.rename_team(conn, party_id, 1, "Sharks")
    survey.new_game(conn, party_id)
    assert names(survey, conn, party_id) == ["Sharks", "Red"]
    survey.rename_team(conn, party_id, 2, "Jets")
    assert peril.view(conn, party_id)["next_names"] == ["Sharks", "Jets"]     # what the judge is asked about
    peril.new_game(conn, db, party_id)
    assert names(peril, conn, party_id) == ["Sharks", "Jets"]
    survey.new_game(conn, party_id, fresh_names=True)
    assert names(survey, conn, party_id) == ["Blue", "Red"]


def test_a_game_already_set_up_gets_the_newer_names_when_the_tv_opens_it(game):
    conn, db, party_id = game
    survey.new_game(conn, party_id)
    survey.rename_team(conn, party_id, 1, "Last week")
    peril.new_game(conn, db, party_id)
    peril.rename_team(conn, party_id, 1, "Sharks")
    peril.pick_teams(conn, party_id, [1, 3])
    peril.remove_team(conn, party_id, 2)
    team_names.carry_over(conn, party_id, "survey")
    assert names(survey, conn, party_id) == ["Sharks", "Red"]                 # Green is Red here
    survey.rename_team(conn, party_id, 2, "Jets")
    team_names.carry_over(conn, party_id, "survey")                           # the page reloads
    assert names(survey, conn, party_id) == ["Sharks", "Jets"]


def test_three_teams_are_not_squeezed_into_two(game):
    conn, db, party_id = game
    survey.new_game(conn, party_id)
    survey.rename_team(conn, party_id, 1, "Jets")
    peril.new_game(conn, db, party_id)
    peril.add_team(conn, party_id, "Owls")
    team_names.carry_over(conn, party_id, "survey")
    assert names(survey, conn, party_id) == ["Jets", "Red"]
    survey.rename_team(conn, party_id, 1, "Bats")
    peril.new_game(conn, db, party_id)
    assert names(peril, conn, party_id) == ["Jets", "Red", "Owls"]            # and back again


def test_a_game_being_played_keeps_its_names(game):
    conn, db, party_id = game
    peril.new_game(conn, db, party_id)
    peril.start(conn, party_id)
    survey.new_game(conn, party_id)
    survey.rename_team(conn, party_id, 1, "Sharks")
    team_names.carry_over(conn, party_id, "peril")
    assert names(peril, conn, party_id) == ["Blue", "Red"]
