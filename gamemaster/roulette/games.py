"""The cabinet's games, from a folder on a Batocera console (GM_CHALLENGES), laid out the way
the Batocera menu shows a system with folders:

    challenges/
      gamelist.xml          names and box art (optional; file names are used without it)
      howto.yaml            what to know about each game (optional, below)
      Fighting/<rom>        one folder per category; each game is a ROM or a link to one
      Fighting/Street Fighter/<rom>   a series: one row on the games reel, the players pick which
      Racing/<rom>
      ...

A series keeps a long-running series from crowding the reel: Mario Kart gets one row like
any other game, and the winner card lists its games to choose from, oldest first. Its name
and art come from the gamelist's folder entry (or its first game).

howto.yaml is keyed by the game's file name (a series' own entries, by its folder's name;
a game's own win over its series'). All of it is optional:

    formats    which challenges it suits (FORMATS: 1v1, 2v2 or ffa, a four-player
               free-for-all). The first reel picks one, and only games that suit it go on
               the others. Without it, all of them; a series suits what any of its games does.
    rule       what to play, where the obvious choice would be wrong or far too long
               ("Minigames only, not the board"). The card shows it under the challenge.
    minutes    about how long one challenge takes, with the rule followed ("About 5 min").
    controls   one plain line for people who don't play much, only where the buttons trip
               people up: "GameCube B is the X button".
    easy       true for games a non-gamer can pick up at once; the card says so.
    familiar   true for games most people already know. Start on the cabinet switches between
               these and all of them (a game in a series is marked itself, not its series).
               With none marked there is no switch.
    tagline, mode, steps   what kind of game it is, and how to start a head-to-head. Sent to
               the page, but the card doesn't show them: the games are easy to find your way round.

    "Kart Game.iso":
      formats: [1v1, ffa]
      minutes: 4
      easy: true
      familiar: true
      rule: One race, not a cup
"""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .. import yaml_file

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
ES_HOME = "/userdata/system"   # the Batocera menu's home folder, its ~ in gamelist paths
# A console's logo, from the Batocera menu's theme (GM_CONSOLE_LOGOS), named <system>.svg
# there, except where the theme spells the system differently.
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
    familiar: bool = False   # most people already know it (a series: any of its games)


@dataclass
class Category:
    name: str
    image: Path | None = None
    games: list[Game] = field(default_factory=list)


# Reading the folder -------------------------------------------------------------------


def load(folder: str | Path | None) -> list[Category]:
    """The categories in a challenges folder, in gamelist order (then by name)."""
    if not folder or not Path(folder).is_dir():
        return []
    folder = Path(folder)
    listed, howto = _read_gamelist(folder), _howto(folder)
    dirs = [d for d in folder.iterdir() if d.is_dir() and d.name not in SKIP_NAMES]
    dirs.sort(key=lambda d: (listed.folders.index(d.name) if d.name in listed.folders else len(listed.folders), d.name.lower()))

    categories = []
    for d in dirs:
        category = Category(listed.names.get(d.name, d.name), listed.images.get(d.name), _games_in(d, d.name, listed, howto))
        for s in d.iterdir():
            if s.is_dir() and not s.name.startswith(".") and s.name not in SKIP_NAMES:
                versions = _games_in(s, f"{d.name}/{s.name}", listed, howto)
                if versions:   # one game is fine too: the reel shows the folder's name (Hockey)
                    category.games.append(_series(s, f"{d.name}/{s.name}", versions, listed, howto))
        category.games.sort(key=lambda g: g.name.lower())
        if category.games:
            categories.append(category)
    return categories


def _games_in(d: Path, prefix: str, listed: _Gamelist, howto: dict[str, dict]) -> list[Game]:
    """The games right in this folder, oldest first (a series reads in release order)."""
    found: list[tuple[int, Game]] = []
    for f in d.iterdir():
        if f.name.startswith(".") or not f.exists() or f.is_dir():
            continue
        key, how = f"{prefix}/{f.name}", howto.get(f.name, {})
        steps = how.get("steps")
        found.append((listed.place.get(key, len(listed.place)), Game(
            name=listed.names.get(key, f.stem), path=f, image=listed.images.get(key), box=listed.boxes.get(key),
            year=listed.years.get(key, ""), system=system_of(f), formats=_formats(how.get("formats")),
            familiar=how.get("familiar") is True, mode=str(how.get("mode") or ""), steps=[str(x) for x in steps] if isinstance(steps, list) else [], **_extras(how))))
    # No year goes last. Then the gamelist's order, which the Batocera menu may shuffle when it rewrites the file.
    return [g for _, g in sorted(found, key=lambda x: (x[1].year or "9999", x[0], x[1].name.lower()))]


def _series(d: Path, key: str, versions: list[Game], listed: _Gamelist, howto: dict[str, dict]) -> Game:
    """A folder of games inside a category, as one row on the reel."""
    return Game(name=listed.names.get(key, d.name), path=d, versions=versions,
                image=listed.images.get(key) or next((v.image for v in versions if v.image), None),
                familiar=any(v.familiar for v in versions),
                formats=[f for f in FORMATS if any(f in v.formats for v in versions)], **_extras(howto.get(d.name, {})))


@dataclass
class _Gamelist:
    """gamelist.xml, by path inside the folder ("Racing/Kart.iso")."""
    names: dict[str, str] = field(default_factory=dict)
    images: dict[str, Path] = field(default_factory=dict)
    boxes: dict[str, Path] = field(default_factory=dict)
    years: dict[str, str] = field(default_factory=dict)
    folders: list[str] = field(default_factory=list)      # in its order
    place: dict[str, int] = field(default_factory=dict)   # each game's place in it: ties after the year keep that order


def _read_gamelist(folder: Path) -> _Gamelist:
    """A missing or broken file means an empty one."""
    out = _Gamelist()
    try:
        entries = ET.parse(folder / "gamelist.xml").getroot()
    except (OSError, ET.ParseError):
        return out
    for entry in entries:
        rel = (entry.findtext("path") or "").strip()
        if not rel:
            continue
        key = os.path.normpath(rel.removeprefix("./"))
        if entry.tag == "folder":
            out.folders.append(key)
        out.place.setdefault(key, len(out.place))
        if entry.findtext("name"):
            out.names[key] = entry.findtext("name").strip()
        shot, box = _media(folder, entry.findtext("image")), _media(folder, entry.findtext("thumbnail"))
        if shot or box:
            out.images[key] = shot or box
        if shot and box:
            out.boxes[key] = box
        released = (entry.findtext("releasedate") or "").strip()   # 20051025T000000
        if released[:4].isdigit():
            out.years[key] = released[:4]
    return out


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
        raw = yaml_file.read(path) or {}
    except (OSError, yaml.YAMLError):
        return {}
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)} if isinstance(raw, dict) else {}


def _extras(how: dict) -> dict:
    """What howto.yaml can say of a game or a series alike, as Game fields; anything odd means none."""
    minutes = how.get("minutes")
    return {"tagline": str(how.get("tagline") or ""), "rule": str(how.get("rule") or ""),
            "controls": str(how.get("controls") or ""),
            "minutes": minutes if isinstance(minutes, int) and not isinstance(minutes, bool) and minutes > 0 else 0,
            "easy": how.get("easy") is True}


def _formats(value) -> list[str]:
    """howto's formats as known FORMATS, in order; missing or none known means all."""
    picked = [f for f in FORMATS if isinstance(value, list) and f in [str(v) for v in value]]
    return picked or list(FORMATS)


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


# For the page -------------------------------------------------------------------------


def as_json(categories: list[Category], played: dict[str, list[str]] | None = None) -> list[dict]:
    """What the page gets: names and image URLs, never file paths."""
    played = played or {}

    def info(g: Game, url: str) -> dict:
        return {"name": g.name, "image": url if g.image else None,
                "box": url.replace("/image/", "/box/") if g.box else None,
                "tagline": g.tagline, "mode": g.mode, "steps": g.steps, "rule": g.rule, "formats": g.formats,
                "minutes": g.minutes, "controls": g.controls, "easy": g.easy, "familiar": g.familiar,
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
