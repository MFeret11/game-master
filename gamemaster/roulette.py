"""Cabinet of Challenge: pull the arm of a three-reel slot machine, play what it stops on.

The games come from a folder on a Batocera console (GM_CHALLENGES), laid out
the way the Batocera menu shows a system with folders:

    challenges/
      gamelist.xml          names and box art (optional; file names are used without it)
      howto.yaml            how to start a head-to-head in each game (optional)
      Fighting/<rom>        one folder per category; each game is a ROM or a link to one
      Fighting/Street Fighter/<rom>   a series: one row on the games reel, the players pick which
      Racing/<rom>
      ...

A series keeps a long-running series from crowding the reel: Mario Kart gets
one row like any other game, and the winner card lists its games to choose
from. Its name and art come from the gamelist's folder entry (or its first game); its games are listed in
gamelist order (put them oldest first).

Played games sit out (played.json in the data folder): a game, or a whole
series, doesn't come up again in any format until Start fresh.
The category reel never stops on the last game's category, so the same kind of
game never comes up twice in a row (but can the time after). Start fresh
(reset_played) forgets it all, for a new party.

Playing a game hands off to batocera/gm-chain: it waits for this screen to
close, asks the Batocera menu to start the game, and reopens the casino when
the game ends (GM_RETURN_ROM), or straight away if the game didn't start. A game
counts as played only once gm-chain has seen it start (settle_play).

howto.yaml is keyed by the game's file name. mode and steps (how to start a
head-to-head) are read and sent to the page, but the card doesn't show them at
the moment: the games are easy enough to find your way round. formats
says which challenges it suits (FORMATS: 1v1, 2v2 or a four-player
free-for-all); the casino's first reel picks one, and only games that suit it
go on the other reels. A game without formats suits them all; a series suits
what any of its games suits. tagline (a few words on what kind of game it is;
a series' is keyed by its folder name) is read and sent to the page, but the
card doesn't show it at the moment. rule (optional, a few words) is what to play,
for a game where the obvious choice would be wrong or far too long ("Minigames
only, not the board"); the card shows it under the challenge. A series' rule is
keyed by its folder name, and a game's own rule wins over it. The same goes
for minutes (about how long one challenge takes, with the rule followed; the
card shows "About 5 min"), controls (one plain line for people who don't play
much, only where the buttons trip people up: "GameCube B is the X button") and
easy (true for games a non-gamer can pick up at once; the card says so).

    "Kart Game.iso":
      formats: [1v1, ffa]
      minutes: 4
      easy: true
      mode: Versus
      steps:
        - Main menu, Multiplayer
        - Pick Versus, then racers and a track
"""

from __future__ import annotations

import json
import os
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import yaml

IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
SKIP_NAMES = {"gamelist.xml", "images", "videos", "manuals"}
HOWTO_FILE = "howto.yaml"
FORMATS = ("1v1", "2v2", "ffa")   # head to head, two teams of two, four for themselves

# The console a game runs on, from the Batocera system folder its link points into
# (/userdata/roms/<system>/...), as the card names it.
CONSOLES = {
    "dreamcast": "Dreamcast", "fbneo": "Arcade", "gamecube": "GameCube", "n64": "Nintendo 64",
    "naomi": "Arcade", "neogeocd": "Neo Geo CD", "nes": "NES", "ports": "PC", "ps2": "PlayStation 2", "psx": "PlayStation",
    "saturn": "Saturn", "snes": "Super Nintendo", "wii": "Wii", "windows": "PC", "xbox": "Xbox",
}
# Its logo, from the Batocera menu's theme (GM_CONSOLE_LOGOS), named <system>.svg
# there, except where the theme spells the system differently.
ES_HOME = "/userdata/system"   # the Batocera menu's home folder, its ~ in gamelist paths
CONSOLE_LOGOS = "/usr/share/emulationstation/themes/es-theme-carbon/art/logos"
LOGO_NAMES = {"gamecube": "gc"}


@dataclass
class Game:
    name: str
    path: Path               # the file the Batocera menu launches
    image: Path | None = None   # a screenshot, or the box when that's all there is
    tagline: str = ""        # what kind of game it is, in a few words
    mode: str = ""           # the game's own name for its head-to-head mode
    steps: list[str] = field(default_factory=list)   # how to get there from the title screen
    formats: list[str] = field(default_factory=lambda: list(FORMATS))   # challenges it suits
    versions: list[Game] = field(default_factory=list)   # a series' games; empty for a single game
    system: str = ""         # the Batocera system it runs on (n64, ps2...), if its link says
    year: str = ""           # when it came out, from the gamelist's releasedate (a series: none)
    box: Path | None = None  # the box cover (gamelist thumbnail), when image is a screenshot
    rule: str = ""           # what to play, where it isn't obvious ("One race, not a cup")
    minutes: int = 0         # about how long one challenge takes; 0 = not written down
    controls: str = ""       # one plain line on the buttons, for people who don't play much
    easy: bool = False       # a non-gamer can pick it up at once


@dataclass
class Category:
    name: str
    image: Path | None = None
    games: list[Game] = field(default_factory=list)


def _media(folder: Path, value: str | None) -> Path | None:
    """A gamelist media path as a file that exists: ./images/x.png, absolute, or
    ~/../roms/... (the Batocera menu writes that for a game once it has been
    played: ~ is its home folder, ES_HOME)."""
    if not value:
        return None
    value = value.strip()
    if value.startswith("~/"):
        value = str(Path(os.environ.get("GM_ES_HOME") or ES_HOME) / value[2:])
    p = Path(value)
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


def system_of(path: Path) -> str:
    """The Batocera system folder a challenge link points into: roms/<system>/..."""
    if not path.is_symlink():
        return ""
    parts = Path(os.readlink(path)).parts
    return parts[parts.index("roms") + 1] if "roms" in parts[:-1] else ""


def logo_path(system: str) -> Path | None:
    """The theme's logo for a console we know, if it is there."""
    if system not in CONSOLES:
        return None
    folder = Path(os.environ.get("GM_CONSOLE_LOGOS") or CONSOLE_LOGOS)
    logo = folder / f"{LOGO_NAMES.get(system, system)}.svg"
    return logo if logo.is_file() else None


def _extras(how: dict) -> dict:
    """howto's rule, minutes, controls and easy, as Game fields; anything odd means none."""
    minutes = how.get("minutes")
    return {"rule": str(how.get("rule") or ""), "controls": str(how.get("controls") or ""),
            "minutes": minutes if isinstance(minutes, int) and not isinstance(minutes, bool) and minutes > 0 else 0,
            "easy": how.get("easy") is True}


def _formats(value) -> list[str]:
    """howto's formats as known FORMATS, in order; missing or none known means all."""
    picked = [f for f in FORMATS if isinstance(value, list) and f in [str(v) for v in value]]
    return picked or list(FORMATS)


def load(folder: str | Path | None) -> list[Category]:
    """The categories in a challenges folder, in gamelist order (then by name)."""
    if not folder:
        return []
    folder = Path(folder)
    if not folder.is_dir():
        return []
    names: dict[str, str] = {}
    images: dict[str, Path] = {}
    years: dict[str, str] = {}
    boxes: dict[str, Path] = {}
    order: list[str] = []
    rank: dict[str, int] = {}   # each game's place in the gamelist: ties after the year keep that order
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
            rank.setdefault(key, len(rank))
            if entry.findtext("name"):
                names[key] = entry.findtext("name").strip()
            shot = _media(folder, entry.findtext("image"))
            box = _media(folder, entry.findtext("thumbnail"))
            if shot or box:
                images[key] = shot or box
            if shot and box:
                boxes[key] = box
            released = (entry.findtext("releasedate") or "").strip()   # 20051025T000000
            if released[:4].isdigit():
                years[key] = released[:4]

    howto = _howto(folder)
    dirs = [d for d in folder.iterdir() if d.is_dir() and d.name not in SKIP_NAMES]
    dirs.sort(key=lambda d: (order.index(d.name) if d.name in order else len(order), d.name.lower()))

    def games_in(d: Path, prefix: str) -> list[Game]:
        found: list[tuple[int, Game]] = []
        for f in d.iterdir():
            if f.name.startswith(".") or not f.exists() or f.is_dir():
                continue
            key = f"{prefix}/{f.name}"
            how = howto.get(f.name, {})
            steps = how.get("steps") or []
            found.append((rank.get(key, len(rank)), Game(
                names.get(key, f.stem), f, images.get(key), str(how.get("tagline") or ""),
                str(how.get("mode") or ""), [str(x) for x in steps] if isinstance(steps, list) else [],
                _formats(how.get("formats")), system=system_of(f), year=years.get(key, ""),
                box=boxes.get(key), **_extras(how))))
        # Oldest first (a series reads in release order); no year goes last. Then the
        # gamelist's order, which the Batocera menu may shuffle when it rewrites the file.
        return [g for _, g in sorted(found, key=lambda x: (x[1].year or "9999", x[0], x[1].name.lower()))]

    categories = []
    for d in dirs:
        cat = Category(names.get(d.name, d.name), images.get(d.name))
        cat.games = games_in(d, d.name)
        for s in d.iterdir():
            if not s.is_dir() or s.name.startswith(".") or s.name in SKIP_NAMES:
                continue
            key = f"{d.name}/{s.name}"
            versions = games_in(s, key)
            if versions:   # one game is fine too: the reel shows the folder's name (Hockey)
                art = images.get(key) or next((v.image for v in versions if v.image), None)
                tagline = str(howto.get(s.name, {}).get("tagline") or "")
                how = howto.get(s.name, {})
                formats = [f for f in FORMATS if any(f in v.formats for v in versions)]
                cat.games.append(Game(names.get(key, s.name), s, art, tagline, versions=versions,
                                      formats=formats, **_extras(how)))
        cat.games.sort(key=lambda g: g.name.lower())
        if cat.games:
            categories.append(cat)
    return categories


# Played games -------------------------------------------------------------------
# {category name: [game or series names played since the last Start fresh],
#  LAST_KEY: the category of the last game played}

PLAYED_FILE = "played.json"
LAST_KEY = "__last__"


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


def reset_played(data_dir: Path) -> None:
    """Every game comes back: forget what has been played."""
    for name in (PLAYED_FILE, PLAYING_FILE, STARTED_FILE):
        (Path(data_dir) / name).unlink(missing_ok=True)


# A game being handed off: written when it is picked, crossed off only if it started.
# gm-chain creates STARTED_FILE once the Batocera menu has it running, and the next
# time the casino loads its games settle_play crosses it off. If it couldn't start,
# gm-chain deletes PLAYING_FILE itself. Without STARTED_FILE settle_play leaves the
# note alone: the hand-off may still be under way (a stray button press can open the
# casino again before the game starts).
PLAYING_FILE = "playing.json"
STARTED_FILE = "started"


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


def as_json(categories: list[Category], played: dict[str, list[str]] | None = None) -> list[dict]:
    """What the page gets: names and image URLs, never file paths."""
    played = played or {}

    def info(g: Game, url: str) -> dict:
        return {"name": g.name, "image": url if g.image else None,
                "box": url.replace("/image/", "/box/") if g.box else None,
                "tagline": g.tagline, "mode": g.mode, "steps": g.steps, "rule": g.rule, "formats": g.formats,
                "minutes": g.minutes, "controls": g.controls, "easy": g.easy,
                "system": g.system if g.system in CONSOLES else "", "console": CONSOLES.get(g.system, ""),
                "logo": f"/api/roulette/logo/{g.system}" if logo_path(g.system) else None, "year": g.year}

    return [{
        "name": c.name,
        "image": f"/api/roulette/image/{ci}" if c.image else None,
        "games": [{**info(g, f"/api/roulette/image/{ci}/{gi}"),
                   "played": g.name in played.get(c.name, []),
                   "versions": [info(v, f"/api/roulette/image/{ci}/{gi}/{vi}") for vi, v in enumerate(g.versions)]}
                  for gi, g in enumerate(c.games)],
    } for ci, c in enumerate(categories)]


def start_game(chain: str, game: Game, return_rom: str | None, started: Path) -> None:
    """Hand off to gm-chain, detached so it outlives this server. It creates
    `started` once the game is running (no return_rom: an empty argument)."""
    args = [chain, str(game.path), return_rom or "", str(started)]
    subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
