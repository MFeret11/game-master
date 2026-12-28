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


def test_a_controller_that_wakes_up_with_a_new_number_is_the_same_one(tmp_path, monkeypatch):
    monkeypatch.setattr(gamepads, "SYS_INPUT", tmp_path)
    for event, uniq, phys in (("event4", "", "usb-1/input0"), ("event9", "", "usb-1/input0"), ("event5", "", "usb-2/input0"),
                              ("event6", "aa:bb", "adapter"), ("event7", "cc:dd", "adapter"), ("event8", "", "")):
        device = tmp_path / event / "device"
        device.mkdir(parents=True)
        (device / "uniq").write_text(uniq + "\n")
        (device / "phys").write_text(phys + "\n")
    ids = {n: gamepads.controller_id(f"event{n}", "Pad") for n in range(4, 10)}
    assert ids[4] == ids[9]                                  # the same receiver, plugged in at the same place
    assert len({ids[n] for n in (4, 5, 6, 7, 8)}) == 5       # two receivers, two Bluetooth pads, one with no address
    assert ids[8] == "event8"
