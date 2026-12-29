"""Fading the playlist: only Spotify, smoothly, and never a crash without it."""

import asyncio
import json

from gamemaster import music


def fake_pactl(monkeypatch, streams):
    said = []

    async def pactl(*args):
        if args[0] == "-f":
            return json.dumps(streams)
        said.append(args)
        next(s for s in streams if str(s["index"]) == args[1])["volume"]["mono"]["value_percent"] = args[2]
        return ""

    monkeypatch.setattr(music, "_pactl", pactl)
    monkeypatch.setattr(music, "STEP_SECONDS", 0)
    return said


def stream(index, name):
    return {"index": index, "properties": {"application.name": name}, "volume": {"mono": {"value_percent": "100%"}}}


def fade(player, *levels):
    async def run():
        for level in levels:
            player.fade_to(level)
            await player.fading
    asyncio.run(run())


def test_it_fades_spotify_and_nothing_else(monkeypatch):
    said = fake_pactl(monkeypatch, [stream(7, "Chromium"), stream(9, "spotify")])
    player = music.Music()
    fade(player, 20)
    assert {args[1] for args in said} == {"9"}
    levels = [int(args[2].rstrip("%")) for args in said]
    assert levels == sorted(levels, reverse=True) and levels[-1] == 20 == player.level
    fade(player, 100)
    assert said[-1] == ("set-sink-input-volume", "9", "100%")


def test_a_new_fade_takes_over_from_where_the_last_one_got_to(monkeypatch):
    said = fake_pactl(monkeypatch, [stream(9, "spotify")])

    async def run():
        player = music.Music()
        player.fade_to(0)
        while len(said) < 5:
            await asyncio.sleep(0)
        player.fade_to(100)
        await player.fading
        return player.level

    assert asyncio.run(run()) == 100
    levels = [int(args[2].rstrip("%")) for args in said]
    assert min(levels) > 0                                 # it turned round before it got there


def test_no_spotify_and_no_pactl_are_fine(monkeypatch):
    said = fake_pactl(monkeypatch, [stream(7, "Chromium")])
    fade(music.Music(), 20)
    assert said == []

    async def missing(*args):
        raise FileNotFoundError("pactl")

    monkeypatch.setattr(music, "_pactl", missing)
    fade(music.Music(), 20)
