"""Playing a game from the Cabinet, the console's side (batocera/gm-chain), with stand-ins for the
console's own programs: what's on the TV, and what the page is told, from the pick to the return."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "batocera" / "gm-chain"
GAME, CABINET = "/roms/Kart Cup.sh", "/roms/Cabinet.sh"

# The console. $T holds its state: game (the game's process number), born (when it started), front
# (menu or page), asked (the cabinet was asked for), and said (what the page was told, and over what).
STAND_INS = {
    "curl": """
        case "$*" in
          *1234/launch*"$GAME"*|*"$GAME"*1234/launch*) sleep "$GAME_LASTS" >/dev/null 2>&1 & echo $! > $T/game; date +%s%N > $T/born; echo menu > $T/front ;;
          *1234/launch*) touch $T/asked ;;
          *back*) told="$*"; echo "${told##*back?} $(wlrctl toplevel list)" >> $T/said ;;
        esac""",
    "wlrctl": """
        alive() { kill -0 "$(cat $T/game 2>/dev/null)" 2>/dev/null; }
        case "$2" in
          focus) echo page > $T/front ;;
          list) if alive && (( ($(date +%s%N) - $(cat $T/born)) / 1000000 >= WINDOW_MS )); then echo "game: Kart Cup"
                elif [ "$(cat $T/front)" = page ]; then echo "org.chromium.Chromium: Cabinet"
                else echo "emulationstation: Menu"; fi ;;
        esac""",
    "ps": """
        if kill -0 "$(cat $T/game 2>/dev/null)" 2>/dev/null; then echo "$(cat $T/game) /usr/bin/python /usr/bin/batocera-launch -rom $GAME -x"
        elif [ -e $T/asked ]; then echo "1 /usr/bin/python /usr/bin/batocera-launch -rom $CABINET -x"; fi""",
    "mount": "",
    "umount": "",
}


@pytest.fixture
def play(tmp_path):
    """Plays a game that shows its window after window_ms and lasts for some seconds; returns what the page was told."""
    if not shutil.which("flock"):
        pytest.skip("needs Linux")
    programs = tmp_path / "bin"
    programs.mkdir()
    for name, body in STAND_INS.items():
        (programs / name).write_text("#!/bin/bash\n" + body)
        (programs / name).chmod(0o755)
    script = tmp_path / "gm-chain"
    script.write_text(SCRIPT.read_text().replace("/tmp/", f"{tmp_path}/").replace("/userdata/system/logs", str(tmp_path))
                      .replace("STEADY_LOOKS=30", "STEADY_LOOKS=5").replace("SETTLE_SECONDS=15", "SETTLE_SECONDS=1"))

    def run(window_ms: int, lasts: float) -> list[str]:
        (tmp_path / "front").write_text("page")
        env = {**os.environ, "PATH": f"{programs}:{os.environ['PATH']}", "T": str(tmp_path), "GAME": GAME, "CABINET": CABINET,
               "WINDOW_MS": str(window_ms), "GAME_LASTS": str(lasts)}
        subprocess.run(["bash", script, GAME, CABINET, tmp_path / "started"], env=env, timeout=30, check=True)
        return (tmp_path / "said").read_text().splitlines()

    return run


def test_the_starting_screen_stays_until_the_game_covers_it(play):
    """The page starts over for the next pick: seen on the TV, that's the reels flashing up before the game."""
    said = play(window_ms=1500, lasts=5)
    assert said[0] == "here=false game: Kart Cup"
    assert said[-1].startswith("here=true org.chromium.Chromium")


def test_a_game_that_never_shows_up_is_told_to_the_page(play):
    """Still on "Starting", the page then says that the game didn't start."""
    said = play(window_ms=99999, lasts=1.5)
    assert [line.split()[0] for line in said] == ["here=true"]
