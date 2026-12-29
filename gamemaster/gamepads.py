"""Game controllers read by the server, for consoles whose browser can't see them.

On a Batocera console the browser runs inside Flatpak, which hides game
controllers from the page. The server runs on the console itself, so it reads
the controllers straight from Linux (/dev/input) and sends what's pressed to
the TV page over the WebSocket. gamepad.js treats these like browser gamepads.

Only on Linux, and only when GM_GAMEPADS=1 (batocera/launch.sh sets it).
No extra libraries: it reads the kernel's input events directly.

Buttons are numbered like the browser's standard gamepad, so the page needs no
second mapping: 0 A, 1 B, 2 X, 3 Y, 4 LB, 5 RB, 8 Back, 9 Start,
12 up, 13 down, 14 left, 15 right, 16 Guide.
"""

from __future__ import annotations

import asyncio
import fcntl
import os
import struct
from dataclasses import dataclass, field
from pathlib import Path

INPUT_DIR = Path("/dev/input")
SYS_INPUT = Path("/sys/class/input")
RESCAN_SECONDS = 2.0                 # how often to look for controllers plugged in later
HOLD_SECONDS = 90.0                  # keeping the controllers to ourselves ends by itself after this long
STICK_THRESHOLD = 0.6                # how far a stick must move to count as a direction

EVENT = struct.Struct("llHHi")       # struct input_event on 64-bit Linux
EV_KEY, EV_ABS = 0x01, 0x03
BTN_SOUTH = 0x130                    # the A button: only gamepads have it
EVIOCGRAB = 0x40044590               # ioctl: only this program hears the device (until it lets go, or ends)

# Linux key code -> standard gamepad button number
BUTTONS = {
    0x130: 0,    # BTN_SOUTH  (A)
    0x131: 1,    # BTN_EAST   (B)
    0x133: 2,    # BTN_NORTH  (X on Xbox-style pads)
    0x134: 3,    # BTN_WEST   (Y on Xbox-style pads)
    0x136: 4,    # BTN_TL
    0x137: 5,    # BTN_TR
    0x13A: 8,    # BTN_SELECT (Back / View)
    0x13B: 9,    # BTN_START
    0x13C: 16,   # BTN_MODE   (Guide)
    0x220: 12,   # BTN_DPAD_UP
    0x221: 13,   # BTN_DPAD_DOWN
    0x222: 14,   # BTN_DPAD_LEFT
    0x223: 15,   # BTN_DPAD_RIGHT
}
ABS_X, ABS_Y, ABS_HAT0X, ABS_HAT0Y = 0x00, 0x01, 0x10, 0x11
UP, DOWN, LEFT, RIGHT = 12, 13, 14, 15

# Virtual devices Batocera makes from real controllers: reading them would double every press.
SKIP_NAMES = ("evmapy", "batocera hotkeys")


def _eviocgabs(axis: int) -> int:
    """ioctl number for EVIOCGABS(axis): read an axis's min and max."""
    size = struct.calcsize("6i")
    return (2 << 30) | (size << 16) | (ord("E") << 8) | (0x40 + axis)


@dataclass
class Pad:
    name: str
    fd: int
    id: str = ""        # the same each time this controller comes back (see controller_id)
    ranges: dict[int, tuple[int, int]] = field(default_factory=dict)
    buttons: set[int] = field(default_factory=set)    # pressed button numbers
    axes: dict[int, float] = field(default_factory=dict)

    def pressed(self) -> list[int]:
        """Buttons held now, with the d-pad hat and left stick turned into directions."""
        out = set(self.buttons)
        hat_x, hat_y = self.axes.get(ABS_HAT0X, 0), self.axes.get(ABS_HAT0Y, 0)
        stick_x, stick_y = self.axes.get(ABS_X, 0), self.axes.get(ABS_Y, 0)
        if hat_y < 0 or stick_y < -STICK_THRESHOLD:
            out.add(UP)
        if hat_y > 0 or stick_y > STICK_THRESHOLD:
            out.add(DOWN)
        if hat_x < 0 or stick_x < -STICK_THRESHOLD:
            out.add(LEFT)
        if hat_x > 0 or stick_x > STICK_THRESHOLD:
            out.add(RIGHT)
        return sorted(out)

    def axis(self, code: int, value: int) -> None:
        if code in (ABS_HAT0X, ABS_HAT0Y):
            self.axes[code] = value
            return
        low, high = self.ranges.get(code, (-32768, 32767))
        middle, half = (low + high) / 2, max((high - low) / 2, 1)
        self.axes[code] = (value - middle) / half


def is_gamepad(event_name: str) -> bool:
    """A device with an A button that isn't one of Batocera's virtual copies."""
    device = SYS_INPUT / event_name / "device"
    try:
        name = (device / "name").read_text().strip()
        words = (device / "capabilities" / "key").read_text().split()
    except OSError:
        return False
    if any(skip in name.lower() for skip in SKIP_NAMES):
        return False
    # The key bitmap is hex words, highest first, each covering 64 codes.
    bits = 0
    for word in words:
        bits = (bits << 64) | int(word, 16)
    return bool(bits >> BTN_SOUTH & 1)


def controller_id(event_name: str, name: str) -> str:
    """What to call a controller: its own address and where it's plugged in.

    Linux may give a controller a new event number each time it wakes up, so that
    alone would make it look like a new one.
    """
    device = SYS_INPUT / event_name / "device"
    parts = []
    for part in ("uniq", "phys"):
        try:
            parts.append((device / part).read_text().strip())
        except OSError:
            parts.append("")
    return "|".join((*parts, name)) if any(parts) else event_name


class Gamepads:
    """Watches /dev/input and calls send({"type": "pads", "pads": [...]}) on every change."""

    def __init__(self, send):
        self.send = send
        self.pads: dict[str, Pad] = {}       # "event18" -> Pad
        self.loop: asyncio.AbstractEventLoop | None = None
        self.task: asyncio.Task | None = None
        self.holding: asyncio.TimerHandle | None = None   # while no other program hears the controllers

    def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.task = asyncio.create_task(self._rescan_forever())

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
        for event_name in list(self.pads):
            self._close(event_name)

    def hold(self, on: bool) -> None:
        """Keep every press to ourselves, also from controllers turned on meanwhile.

        While the screens change hands around a game, the Batocera menu runs for a moment
        underneath, and a press would open whatever is selected there (batocera/gm-chain).
        """
        if self.holding:
            self.holding.cancel()
        self.holding = self.loop.call_later(HOLD_SECONDS, self.hold, False) if on else None
        for pad in self.pads.values():
            self._grab(pad, on)

    def _grab(self, pad: Pad, on: bool) -> None:
        try:
            fcntl.ioctl(pad.fd, EVIOCGRAB, int(on))
        except OSError:            # another program has it, or it was unplugged just now
            pass

    def snapshot(self) -> dict:
        return {"type": "pads", "pads": [
            {"id": pad.id, "name": pad.name, "pressed": pad.pressed()}
            for event_name, pad in sorted(self.pads.items())
        ]}

    async def _rescan_forever(self) -> None:
        while True:
            self._rescan()
            await asyncio.sleep(RESCAN_SECONDS)

    def _rescan(self) -> None:
        present = {p.name for p in INPUT_DIR.glob("event*")}
        for event_name in list(self.pads):
            if event_name not in present:
                self._close(event_name)
        for event_name in sorted(present - set(self.pads)):
            if is_gamepad(event_name):
                self._open(event_name)

    def _open(self, event_name: str) -> None:
        try:
            name = (SYS_INPUT / event_name / "device" / "name").read_text().strip()
            fd = os.open(INPUT_DIR / event_name, os.O_RDONLY | os.O_NONBLOCK)
        except OSError:            # unplugged just now: the next look finds it if it comes back
            return
        known = controller_id(event_name, name)
        if any(p.id == known for p in self.pads.values()):    # two that can't be told apart
            known = f"{known}|{event_name}"
        pad = Pad(name=name, fd=fd, id=known)
        for axis in (ABS_X, ABS_Y):
            try:
                info = fcntl.ioctl(fd, _eviocgabs(axis), bytes(struct.calcsize("6i")))
                _, low, high, *_ = struct.unpack("6i", info)
                pad.ranges[axis] = (low, high)
            except OSError:
                pass
        self.pads[event_name] = pad
        if self.holding:
            self._grab(pad, True)
        self.loop.add_reader(fd, self._read, event_name)
        self._changed()

    def _close(self, event_name: str) -> None:
        pad = self.pads.pop(event_name, None)
        if pad:
            self.loop.remove_reader(pad.fd)
            os.close(pad.fd)
            self._changed()

    def _read(self, event_name: str) -> None:
        pad = self.pads.get(event_name)
        if not pad:
            return
        try:
            data = os.read(pad.fd, EVENT.size * 64)
        except BlockingIOError:
            return
        except OSError:            # unplugged
            return self._close(event_name)
        before = pad.pressed()
        for offset in range(0, len(data) - EVENT.size + 1, EVENT.size):
            _, _, kind, code, value = EVENT.unpack_from(data, offset)
            if kind == EV_KEY and code in BUTTONS:
                (pad.buttons.add if value else pad.buttons.discard)(BUTTONS[code])
            elif kind == EV_ABS and code in (ABS_X, ABS_Y, ABS_HAT0X, ABS_HAT0Y):
                pad.axis(code, value)
        if pad.pressed() != before:
            self._changed()

    def _changed(self) -> None:
        asyncio.ensure_future(self.send(self.snapshot()))
