"""The short address (short_name.py), and the pages behind it."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from gamemaster import short_name
from gamemaster.app import create_app


@pytest.fixture
def fake_avahi(tmp_path, monkeypatch):
    """An avahi-publish-address that writes down what it was asked and stays, like the real one."""
    asked = tmp_path / "asked"
    program = tmp_path / "bin" / "avahi-publish-address"
    program.parent.mkdir()
    program.write_text(f'#!/bin/sh\necho "$@" >> {asked}\nexec sleep 30\n')
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{program.parent}:/usr/bin:/bin")
    monkeypatch.setattr(short_name, "SETTLE_SECONDS", 0.3)
    monkeypatch.setattr(short_name, "CHECK_SECONDS", 0.05)
    return asked


async def until(true):
    for _ in range(100):
        if true():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("it never happened")


def test_the_name_follows_the_machine_to_another_network(fake_avahi, monkeypatch):
    where = ["127.0.0.1"]
    monkeypatch.setattr(short_name, "lan_ip", lambda: where[0])

    async def evening():
        name = short_name.ShortName("party.local")
        name.start()
        await asyncio.sleep(0.2)
        assert name.url is None and not fake_avahi.exists()      # no network yet
        where[0] = "10.0.0.5"
        await until(lambda: name.url == "http://party.local")
        where[0] = "10.0.0.9"
        await until(lambda: len(fake_avahi.read_text().splitlines()) == 2 and name.url)
        avahi = name._avahi
        await name.stop()
        assert avahi.returncode is not None and name.url is None
    asyncio.run(evening())
    assert fake_avahi.read_text().splitlines() == ["-R party.local 10.0.0.5", "-R party.local 10.0.0.9"]


def test_without_avahi_there_is_no_short_address(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(short_name, "lan_ip", lambda: "10.0.0.5")

    async def evening():
        name = short_name.ShortName("party.local")
        name.start()
        await asyncio.sleep(0.2)
        assert name.url is None
        await name.stop()
    asyncio.run(evening())


def test_the_tv_shows_the_short_address_and_the_codes_keep_the_numbers(tmp_path):
    with TestClient(create_app(data_dir=tmp_path, port=8765)) as client:
        numbers = client.get("/api/info").json()
        assert numbers["judge_url"].endswith(":8765/judge")
        code = client.get("/qr.svg?to=judge").content
        client.app.state.server.short_name = short_name.ShortName("party.local")
        client.app.state.server.short_name.url = "http://party.local"
        short = client.get("/api/info").json()
        assert short["judge_url"] == "http://party.local/judge" and short["buzz_url"] == "http://party.local/buzz"
        assert client.get("/qr.svg?to=judge").content == code
        client.app.state.server.short_name = None


def test_buzz_opens_the_buzzer_of_the_game_on_the_tv(tmp_path):
    with TestClient(create_app(data_dir=tmp_path, port=8765), follow_redirects=False) as client:
        assert client.get("/buzz").status_code == 200             # nothing on yet: Peril's
        assert client.get("/red").headers["location"] == "/buzz?team=2"
        client.get("/survey")
        assert client.get("/buzz").headers["location"] == "/buzz?game=survey"
        assert client.get("/buzz?team=1").headers["location"] == "/buzz?team=1&game=survey"
        assert client.get("/buzz?game=survey").status_code == 200
        assert client.get("/buzz?game=peril").status_code == 200  # asked for by name
        assert client.get("/Blue").headers["location"] == "/buzz?team=1"
