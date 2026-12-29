"""Which games have been played, and handing one to the console.

A played game, or a whole series, sits out in every format until Start fresh (played.json in
the data folder). The category reel never stops on the last game's category, so the same kind
of game never comes up twice in a row (but can the time after).

Playing a game starts batocera/gm-chain, which asks the Batocera menu for it and brings the
cabinet back when it ends. The page and this server stay open behind the game. It counts as
played only once gm-chain has seen it start: gm-chain creates STARTED_FILE then, and the next
time the cabinet loads its games settle_play crosses it off. If it couldn't start, gm-chain
deletes PLAYING_FILE itself. Without STARTED_FILE settle_play leaves the note alone: the
hand-off may still be under way (a stray press can open the cabinet again before the game starts).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from .games import Category, Game

PLAYED_FILE = "played.json"      # {category name: [game or series names played since the last Start fresh],
LAST_KEY = "__last__"            #  LAST_KEY: the category of the last game played}
PLAYING_FILE = "playing.json"    # the game being handed off
STARTED_FILE = "started"         # it's running


def load_played(data_dir: Path) -> dict[str, list[str]]:
    try:
        raw = json.loads((Path(data_dir) / PLAYED_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): [str(x) for x in v] for k, v in raw.items() if isinstance(v, list)}


def last_category(data_dir: Path) -> str | None:
    """The category of the last game played, if any."""
    try:
        raw = json.loads((Path(data_dir) / PLAYED_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    last = raw.get(LAST_KEY) if isinstance(raw, dict) else None
    return last if isinstance(last, str) else None


def mark_played(data_dir: Path, category: Category, game: Game) -> None:
    """Note a game as played: it sits out, whatever the format, until reset_played."""
    played = load_played(data_dir)
    played[category.name] = [n for n in played.get(category.name, []) if n != game.name] + [game.name]
    played[LAST_KEY] = category.name
    path = Path(data_dir) / PLAYED_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(played, indent=1), encoding="utf-8")
    tmp.replace(path)


def reset_played(data_dir: Path) -> None:
    """Every game comes back: forget what has been played."""
    for name in (PLAYED_FILE, PLAYING_FILE, STARTED_FILE):
        (Path(data_dir) / name).unlink(missing_ok=True)


# Handing a game to the console --------------------------------------------------------


def begin_play(data_dir: Path, category: Category, game: Game,
               picked: Game | None = None, format: str | None = None) -> Path:
    """Note the game being handed off; returns the file gm-chain creates once it starts.
    `file` (the picked game's file name) and `format` tell Batocera's challenge-launch
    which ready-to-play save to load: one made for that format, if there is one."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    started = data_dir / STARTED_FILE
    started.unlink(missing_ok=True)
    (data_dir / PLAYING_FILE).write_text(
        json.dumps({"category": category.name, "game": game.name,
                    "file": (picked or game).path.name, "format": format}), encoding="utf-8")
    return started


def start_game(chain: str, game: Game, return_rom: str | None, started: Path) -> None:
    """Hand off to gm-chain, detached so it outlives this server. It creates
    `started` once the game is running (no return_rom: an empty argument)."""
    args = [chain, str(game.path), return_rom or "", str(started)]
    subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def settle_play(data_dir: Path, categories: list[Category]) -> None:
    """Cross off the last game handed off, once it has started."""
    data_dir = Path(data_dir)
    playing, started = data_dir / PLAYING_FILE, data_dir / STARTED_FILE
    if not started.exists():
        return
    try:
        raw = json.loads(playing.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = None
    if isinstance(raw, dict):
        category = next((c for c in categories if c.name == raw.get("category")), None)
        game = next((g for g in category.games if g.name == raw.get("game")), None) if category else None
        if game:
            mark_played(data_dir, category, game)
    playing.unlink(missing_ok=True)
    started.unlink(missing_ok=True)
