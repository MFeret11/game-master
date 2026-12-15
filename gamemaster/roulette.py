"""Challenge Roulette: pick a kind of game, spin a wheel, play what it lands on.

The games come from a folder on a Batocera console (GM_CHALLENGES), laid out
the way the Batocera menu shows a system with folders:

    challenges/
      gamelist.xml          names and box art (optional; file names are used without it)
      howto.yaml            how to start a head-to-head in each game (optional)
      Fighting/<rom>        one folder per category; each game is a ROM or a link to one
      Racing/<rom>
      ...

Playing a game hands off to batocera/gm-chain: it waits for this screen to
close, asks the Batocera menu to start the game, and reopens the roulette when
the game ends (GM_RETURN_ROM).

howto.yaml is keyed by the game's file name. The winner card shows a one-line
tagline, the mode to pick and a few steps, so nobody has to hunt through the
game's menus:

    "Kart Game.iso":
      tagline: Kart racing with items
      mode: Versus
      steps:
        - Main menu, Multiplayer
        - Pick Versus, then racers and a track
"""

from __future__ import annotations

import os
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import yaml

IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
SKIP_NAMES = {"gamelist.xml", "images", "videos", "manuals"}
HOWTO_FILE = "howto.yaml"


@dataclass
class Game:
    name: str
    path: Path               # the file the Batocera menu launches
    image: Path | None = None
    tagline: str = ""        # what kind of game it is, in a few words
    mode: str = ""           # the game's own name for its head-to-head mode
    steps: list[str] = field(default_factory=list)   # how to get there from the title screen


@dataclass
class Category:
    name: str
    image: Path | None = None
    games: list[Game] = field(default_factory=list)


def _media(folder: Path, value: str | None) -> Path | None:
    """A gamelist media path (./images/x.png or absolute) as a file that exists."""
    if not value:
        return None
    p = Path(value.strip())
    p = p if p.is_absolute() else folder / p
    return p if p.is_file() and p.suffix.lower() in IMAGE_TYPES else None


def _howto(folder: Path) -> dict[str, dict]:
    """howto.yaml as {file name: {mode, steps}}; a missing or broken file means none."""
    path = folder / HOWTO_FILE
    if not path.is_file():
        return {}
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)} if isinstance(raw, dict) else {}


def load(folder: str | Path | None) -> list[Category]:
    """The categories in a challenges folder, in gamelist order (then by name)."""
    if not folder:
        return []
    folder = Path(folder)
    if not folder.is_dir():
        return []
    names: dict[str, str] = {}
    images: dict[str, Path] = {}
    order: list[str] = []
    gamelist = folder / "gamelist.xml"
    if gamelist.is_file():
        try:
            root = ET.parse(gamelist).getroot()
        except ET.ParseError:
            root = ET.Element("gameList")
        for entry in root:
            rel = (entry.findtext("path") or "").strip()
            if not rel:
                continue
            key = os.path.normpath(rel.removeprefix("./"))
            if entry.tag == "folder":
                order.append(key)
            if entry.findtext("name"):
                names[key] = entry.findtext("name").strip()
            img = _media(folder, entry.findtext("image") or entry.findtext("thumbnail"))
            if img:
                images[key] = img

    howto = _howto(folder)
    dirs = [d for d in folder.iterdir() if d.is_dir() and d.name not in SKIP_NAMES]
    dirs.sort(key=lambda d: (order.index(d.name) if d.name in order else len(order), d.name.lower()))
    categories = []
    for d in dirs:
        cat = Category(names.get(d.name, d.name), images.get(d.name))
        for f in sorted(d.iterdir(), key=lambda f: f.name.lower()):
            if f.name.startswith(".") or not f.exists() or f.is_dir():
                continue
            key = f"{d.name}/{f.name}"
            how = howto.get(f.name, {})
            steps = how.get("steps") or []
            cat.games.append(Game(names.get(key, f.stem), f, images.get(key), str(how.get("tagline") or ""),
                                  str(how.get("mode") or ""), [str(x) for x in steps] if isinstance(steps, list) else []))
        cat.games.sort(key=lambda g: g.name.lower())
        if cat.games:
            categories.append(cat)
    return categories


def as_json(categories: list[Category]) -> list[dict]:
    """What the page gets: names and image URLs, never file paths."""
    return [{
        "name": c.name,
        "image": f"/api/roulette/image/{ci}" if c.image else None,
        "games": [{"name": g.name, "image": f"/api/roulette/image/{ci}/{gi}" if g.image else None,
                   "tagline": g.tagline, "mode": g.mode, "steps": g.steps}
                  for gi, g in enumerate(c.games)],
    } for ci, c in enumerate(categories)]


def start_game(chain: str, game: Game, return_rom: str | None) -> None:
    """Hand off to gm-chain, detached so it outlives this server."""
    args = [chain, str(game.path)] + ([return_rom] if return_rom else [])
    subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
