"""Where things are in this folder."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"      # the pages
GAMES = ROOT / "games"        # the lists the repo ships
DATA = ROOT / "data"          # the party's own files, never committed (GM_DATA puts them elsewhere)
