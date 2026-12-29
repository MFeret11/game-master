"""Plays every browser test at once: the same list GitHub runs (.github/workflows/ci.yml).
For a computer with cores and memory to spare: about 8 of each. Not the Raspberry Pi.

Usage:  uv run python tools/play_all.py            # on this computer
        uv run python tools/play_all.py --on-pc    # on a faster one, with the files as they are now, committed or not
The faster one needs Linux (WSL will do), Python, Chrome or Chromium, and an SSH login. Where it
is goes in data/test_pc.yaml, which is never committed:

    ssh: [-p, "2222", -i, /path/to/key, me@192.0.2.20]      # what you'd type after "ssh"

Each game's output and pictures end up in the shots folder of the computer that ran it.
"""

from __future__ import annotations

import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
SETTINGS = ROOT / "data" / "test_pc.yaml"
SHOTS = ROOT / "shots"
MOST_SECONDS = 600                # for one game; the longest takes about half of that on a Raspberry Pi
CLUES = ["data/clues.db", "data/peril-approved.txt", "data/peril-easy.yaml"]   # not in git, but the games use them

# On the PC: a folder of its own, emptied each time except for the Python environment.
PC_FOLDER = "game-master-tests"
UNPACK = f"mkdir -p {PC_FOLDER} && cd {PC_FOLDER} && rm -rf app && mkdir app && tar --warning=no-timestamp -xf - -C app"
RUN = f"""cd {PC_FOLDER} && export UV_PROJECT_ENVIRONMENT="$PWD/env" &&
{{ [ -x uv/bin/uv ] || {{ python3 -m venv uv && uv/bin/pip install -q uv; }}; }} &&
cd app && ../uv/bin/uv sync -q --locked && "$UV_PROJECT_ENVIRONMENT/bin/python" tools/play_all.py"""


def games() -> list[str]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["play"]["strategy"]["matrix"]["game"]


def play(game: str) -> tuple[str, bool, float, str]:
    """(the game, whether it went well, seconds, what it said)"""
    script, *options = game.split()
    shots = SHOTS / game.replace(".py", "").replace(" --", "-")
    shots.mkdir(parents=True, exist_ok=True)
    began = time.monotonic()
    try:
        done = subprocess.run([sys.executable, ROOT / "tools" / script, *options, "--shots", shots], cwd=ROOT,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=MOST_SECONDS)
        well, said = done.returncode == 0, done.stdout
    except subprocess.TimeoutExpired as err:
        well, said = False, f"{(err.stdout or b'').decode(errors='replace')}\nstopped after {MOST_SECONDS} s"
    (shots / "output.txt").write_text(said, encoding="utf-8")
    return game, well, time.monotonic() - began, said


def play_here() -> int:
    failed = []
    began = time.monotonic()
    with ThreadPoolExecutor(len(games())) as pool:
        for playing in as_completed([pool.submit(play, game) for game in games()]):
            game, well, seconds, said = playing.result()
            print(f"  {'passed' if well else 'FAILED'}  {game}  ({seconds:.0f} s)", flush=True)
            if not well:
                failed.append(game)
                print("\n".join("      " + line for line in said.splitlines()[-25:]), flush=True)
    print(f"{f'{len(failed)} failed' if failed else 'All passed'}, in {time.monotonic() - began:.0f} s")
    return 1 if failed else 0


def play_on_pc() -> int:
    if not SETTINGS.exists():
        print(f"First say where the PC is, in {SETTINGS.relative_to(ROOT)}: see the top of {Path(__file__).name}.")
        return 1
    ssh = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", *yaml.safe_load(SETTINGS.read_text(encoding="utf-8"))["ssh"]]
    listed = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT, check=True,
                            capture_output=True, text=True).stdout.splitlines()
    files = [f for f in [*listed, *CLUES] if (ROOT / f).is_file()]
    pack = subprocess.Popen(["tar", "-cf", "-", "--", *files], cwd=ROOT, stdout=subprocess.PIPE)
    sent = subprocess.run([*ssh, UNPACK], stdin=pack.stdout)
    pack.stdout.close()
    if pack.wait() or sent.returncode:
        print("Couldn't send the files. Is the PC on, with its Ubuntu window open?")
        return 1
    print("Sent to the PC, playing there", flush=True)
    return subprocess.run([*ssh, RUN]).returncode


if __name__ == "__main__":
    sys.exit(play_on_pc() if "--on-pc" in sys.argv[1:] else play_here())
