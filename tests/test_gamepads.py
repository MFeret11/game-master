"""The server's controller reader (gamepads.py), with files standing in for /dev/input."""

import asyncio

from gamemaster import gamepads


def test_a_controller_that_vanishes_while_opening_does_not_stop_the_watch(tmp_path, monkeypatch):
    dev, sys_input = tmp_path / "input", tmp_path / "sys"
    dev.mkdir()
    monkeypatch.setattr(gamepads, "INPUT_DIR", dev)
    monkeypatch.setattr(gamepads, "SYS_INPUT", sys_input)
    monkeypatch.setattr(gamepads, "RESCAN_SECONDS", 0.01)
    monkeypatch.setattr(gamepads, "is_gamepad", lambda name: True)   # it was there a moment ago
    (dev / "event1").touch()   # no name file: gone from /sys by the time it is opened

    async def run():
        async def send(message):
            pass

        pads = gamepads.Gamepads(send)
        pads.start()
        await asyncio.sleep(0.05)
        assert not pads.task.done() and pads.pads == {}
        await pads.stop()

    asyncio.run(run())
