"""Puts this version of Game Master on the console, in one go: turns the console on, checks that
nobody is playing, backs up, installs, opens every game to see that it works, and turns the
console off again if it was off. If anything fails, the old version goes back.

Usage:  uv run python tools/update_console.py          # the last commit
        uv run python tools/update_console.py --log    # the console's problem log, to read here
Where the console is goes in data/console.yaml, which is never committed:

    ssh: root@192.0.2.10           # as you'd type it, with a key and not a password
    mac: "00:00:5e:00:53:01"       # to turn it on over the network
    broadcast: 192.0.2.255         # your network's last address

The part that runs on the console is batocera/update.sh.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SETTINGS = ROOT / "data" / "console.yaml"
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=3"]
WAKE_SECONDS = 90
WAKE_AGAIN_SECONDS = 15          # the first wake-up call doesn't always take
LOG = "/userdata/gamemaster/app/data/problems.log"
SOURCE = "/tmp/gm-src"           # where the new version waits on the console


class Console:
    def __init__(self, settings: dict):
        self.ssh, self.mac = settings["ssh"], settings["mac"]
        self.broadcast = settings.get("broadcast", "255.255.255.255")

    def run(self, command: str, **options) -> subprocess.CompletedProcess:
        return subprocess.run([*SSH, self.ssh, command], **options)

    def on(self) -> bool:
        return self.run("true", capture_output=True).returncode == 0

    def wake(self) -> None:
        packet = b"\xff" * 6 + bytes.fromhex(self.mac.replace(":", "")) * 16
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            for _ in range(5):
                s.sendto(packet, (self.broadcast, 9))
                time.sleep(0.2)

    def turn_on(self) -> bool:
        """Whether it's on, after asking it to for a while."""
        end, call_at = time.monotonic() + WAKE_SECONDS, 0.0
        while time.monotonic() < end:
            if time.monotonic() >= call_at:
                self.wake()
                call_at = time.monotonic() + WAKE_AGAIN_SECONDS
            if self.on():
                return True
            time.sleep(1)
        return False

    def turn_off(self) -> None:
        self.run("sync; (sleep 1; poweroff) >/dev/null 2>&1 &")

    def send(self, commit: str) -> bool:
        """The files of a commit, in SOURCE on the console."""
        archive = subprocess.Popen(["git", "archive", commit], cwd=ROOT, stdout=subprocess.PIPE)
        sent = self.run(f"rm -rf {SOURCE} && mkdir -p {SOURCE} && tar -xf - -C {SOURCE}", stdin=archive.stdout)
        return archive.wait() == 0 and sent.returncode == 0


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def update(console: Console) -> int:
    if git("status", "--porcelain"):
        print("There are changes that aren't committed. Commit them first: the console gets the last commit.")
        return 1
    print(f"Updating the console to {git('log', '-1', '--format=%h %s')}")
    was_on = console.on()
    if not was_on:
        print("  Turning it on")
        if not console.turn_on():
            print("  It didn't wake up. Is it plugged in?")
            return 1
    try:
        if not console.send("HEAD"):
            print("  Couldn't copy the files to it.")
            return 1
        # Already on: somebody may be looking at the TV, so the games don't open on it.
        return console.run(f"bash {SOURCE}/batocera/update.sh {'' if was_on else '--screens'}; "
                           f"result=$?; rm -rf {SOURCE}; exit $result").returncode
    finally:
        if not was_on:
            print("  Turning it off again")
            console.turn_off()


def main() -> int:
    sys.stdout.reconfigure(line_buffering=True)   # in step with what the console prints
    if not SETTINGS.exists():
        print(f"First say where the console is, in {SETTINGS.relative_to(ROOT)}: see the top of {Path(__file__).name}.")
        return 1
    console = Console(yaml.safe_load(SETTINGS.read_text(encoding="utf-8")))
    if "--log" in sys.argv[1:]:
        if not console.on():
            print("The console is off.")
            return 1
        console.run(f"cat {LOG}.1 {LOG} 2>/dev/null")
        return 0
    return update(console)


if __name__ == "__main__":
    sys.exit(main())
