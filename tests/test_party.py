import pytest

from gamemaster import party
from gamemaster.db import connect, transaction


@pytest.fixture
def conn(tmp_path):
    return connect(tmp_path / "gm.db")


def test_first_start_creates_one_party_that_a_restart_keeps(tmp_path):
    conn = connect(tmp_path / "gm.db")
    p = party.current_party(conn)
    assert party.current_party(conn)["id"] == p["id"]
    conn.close()
    assert party.current_party(connect(tmp_path / "gm.db"))["id"] == p["id"]


@pytest.mark.parametrize("name", ["", "   ", "x" * 21])
def test_bad_names_are_refused(name):
    with pytest.raises(party.ActionError) as err:
        party.clean_name(name)
    assert err.value.code == "bad_name"


def test_names_are_tidied():
    assert party.clean_name("  Sam   Rivera ") == "Sam Rivera"


def test_every_logged_action_bumps_the_version(conn):
    pid = party.current_party(conn)["id"]
    before = party.snapshot(conn, pid)["version"]
    with transaction(conn):
        party._event(conn, pid, None, "test", "Something happened")
    assert party.snapshot(conn, pid)["version"] == before + 1
