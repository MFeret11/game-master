"""Fake controllers for the browser tests, the way the console sees them: through the server's
Linux input reader (gamemaster/gamepads.py). Each one is a pipe standing in for
/dev/input/eventN, fed real kernel input events (key codes and d-pad hat axes).
"""

from __future__ import annotations

import os
import shutil
import struct
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke import Server  # noqa: E402

# Buttons, numbered as in the browser's standard gamepad.
A, B, X, SELECT, START, UP, DOWN, LEFT, RIGHT = 0, 1, 2, 8, 9, 12, 13, 14, 15
LOOK_SECONDS = 2.5        # the server looks for new controllers every 2 seconds

# Linux input events, as the kernel sends them (see gamemaster/gamepads.py).
EVENT = struct.Struct("llHHi")
EV_KEY, EV_ABS = 0x01, 0x03
ABS_HAT0X, ABS_HAT0Y = 0x10, 0x11
KEY_CODE = {A: 0x130, B: 0x131, X: 0x133, SELECT: 0x13A, START: 0x13B}
HAT = {UP: (ABS_HAT0Y, -1), DOWN: (ABS_HAT0Y, 1), LEFT: (ABS_HAT0X, -1), RIGHT: (ABS_HAT0X, 1)}
HOLD_SECONDS = 0.12


class FakeInput:
    """Pretend /dev/input and /sys/class/input folders, with controllers made of pipes."""

    def __init__(self, folder: Path):
        self.dev, self.sys = folder / "input", folder / "sys"
        self.dev.mkdir()
        self.sys.mkdir()
        self.writers: dict[int, int] = {}
        self.number: dict[int, int] = {}      # controller -> its event number now

    def add(self, i: int):
        # Like Linux, a new event number each time; "phys" says where it's plugged in.
        number = self.number[i] = self.number.get(i, i - 20) + 20
        device = self.sys / f"event{number}" / "device"
        (device / "capabilities").mkdir(parents=True)
        (device / "name").write_text("Fake pad\n")
        (device / "uniq").write_text("\n")
        (device / "phys").write_text(f"usb-{i}/input0\n")
        # The key bitmap: hex words of 64 codes each, highest first. Set BTN_SOUTH (A).
        words = [0] * (KEY_CODE[A] // 64 + 1)
        words[KEY_CODE[A] // 64] = 1 << (KEY_CODE[A] % 64)
        (device / "capabilities" / "key").write_text(" ".join(f"{w:x}" for w in reversed(words)) + "\n")
        pipe = self.dev / f"event{number}"
        os.mkfifo(pipe)
        # Held open for writing (read+write so it doesn't wait), so the server never reads end-of-file.
        self.writers[i] = os.open(pipe, os.O_RDWR | os.O_NONBLOCK)

    def remove(self, i: int):
        os.close(self.writers.pop(i))
        (self.dev / f"event{self.number[i]}").unlink()
        shutil.rmtree(self.sys / f"event{self.number[i]}")

    def send(self, i: int, kind: int, code: int, value: int):
        os.write(self.writers[i], EVENT.pack(0, 0, kind, code, value) + EVENT.pack(0, 0, 0, 0, 0))

    def hold(self, i: int, button: int, down: bool):
        if button in HAT:
            axis, value = HAT[button]
            self.send(i, EV_ABS, axis, value if down else 0)
        else:
            self.send(i, EV_KEY, KEY_CODE[button], int(down))

    def press(self, i: int, button: int):
        for down in (True, False):
            self.hold(i, button, down)
            time.sleep(HOLD_SECONDS)


def pad_server(port: int, data: Path, fake: FakeInput, settings: dict[str, str] | None = None) -> Server:
    """The app with GM_GAMEPADS=1, reading the fake input folders."""
    code = ("import pathlib, runpy, sys; import gamemaster.gamepads as g; "
            "g.INPUT_DIR = pathlib.Path(sys.argv[1]); g.SYS_INPUT = pathlib.Path(sys.argv[2]); "
            "runpy.run_module('gamemaster', run_name='__main__')")
    return Server(port, data, {"GM_GAMEPADS": "1", **(settings or {})}, ["-c", code, str(fake.dev), str(fake.sys)])
