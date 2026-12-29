"""The games list: read, checked, and explained when something's wrong (SPEC §5.2)."""

from pathlib import Path

import pytest

from gamemaster.night import games_list

STARTER = Path(__file__).resolve().parent.parent / "games" / "starter.yaml"
GROUP = "- name: Everyone\n  group: true\n"


def write(tmp_path, text):
    path = tmp_path / "games.yaml"
    path.write_text(text)
    return path


def test_starter_list_is_valid_and_covers_every_kind_of_match():
    games = games_list.read_file(STARTER)
    assert any(g["opener"] for g in games)
    for kind in games_list.KINDS:
        assert sum(kind in g["play"] for g in games) >= 10, f"too few {kind} games for a night"


@pytest.mark.parametrize("body, problem", [
    ("rule: No kind given", "needs 'play'"),
    ("play: [5v5]", "play.0"),
    ("play: [1v1, 1v1]", "only be listed once"),
    ("play: [1v1]\n  group: true", "has no 'play'"),
    ("play: [1v1]\n  sides: 2", "for group games"),
    ("play: [1v1]\n  when: tomorrow", "when"),
    ("play: [1v1]\n  colour: red", "colour"),
])
def test_bad_games_are_explained(tmp_path, body, problem):
    with pytest.raises(ValueError) as err:
        games_list.read_file(write(tmp_path, f"{GROUP}- name: Thing\n  {body}\n"))
    assert problem in str(err.value) and "Thing" in str(err.value)


@pytest.mark.parametrize("text, problem", [
    ("name: Not a list", "a list"),
    ("- name: Duel\n  play: [1v1]\n", "group game"),
    (GROUP, "challenges"),
    (GROUP + "- name: Duel\n  play: [1v1]\n- name: duel\n  play: [2v2]\n", "listed twice"),
])
def test_bad_lists_are_explained(tmp_path, text, problem):
    with pytest.raises(ValueError, match=problem):
        games_list.read_file(write(tmp_path, text))


def test_the_groups_own_list_wins(tmp_path):
    assert games_list.own_or_starter(tmp_path, STARTER) == STARTER
    own = write(tmp_path, GROUP)
    assert games_list.own_or_starter(tmp_path, STARTER) == own
