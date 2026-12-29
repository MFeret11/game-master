"""Makes the small copies of the fonts that the pages load (static/fonts/*.woff2) from the full
ones beside them (*.ttf, which tools/make_art.py draws with).

A phone gets its page over the party's Wi-Fi, and the fonts were most of what it had to fetch.
Compressed they're about a third of the size. Nunito Sans also leaves out what no page uses: its
width, and the height of its lowercase letters. Every character stays, for people's names.

Usage:  uv run --with "fonttools[woff]" python tools/web_fonts.py
Only needed after changing a font.
"""

from __future__ import annotations

from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

FONTS = Path(__file__).resolve().parent.parent / "static" / "fonts"
UNUSED = {"NunitoSans": {"wdth": 100, "YTLC": 500}}   # a variable font's axes that stay at one value

for full in sorted(FONTS.glob("*.ttf")):
    font = TTFont(full)
    if full.stem in UNUSED:
        font = instantiateVariableFont(font, UNUSED[full.stem])
    font.flavor = "woff2"
    small = full.with_suffix(".woff2")
    font.save(small)
    print(f"{small.name}: {full.stat().st_size // 1024} KB -> {small.stat().st_size // 1024} KB")
