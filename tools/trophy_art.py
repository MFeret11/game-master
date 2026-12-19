"""Draws the Game Master trophy for Batocera's menu: the system's character and
hardware pictures (the prize shown beside GAME MASTER).

    PYTHONPATH=.venv/lib/python3.*/site-packages python3 tools/trophy_art.py

It's the same trophy the Challenge Casino cabinet has on its control panel (TROPHY
in static/cabinet.js), the party's real one: a fluted gold cup with scroll
handles on a black block with gold nameplates. It's rendered from that drawing in
headless Chromium, so the menu and the cabinet always match. Writes
batocera/art/system/character.png and hardware.png, and static/trophy.png for the
games' winner screens (brand.js).
"""

from __future__ import annotations

import base64
import io
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from casino_art import fit  # noqa: E402
from smoke import ROOT, Browser, Server, free_port  # noqa: E402

SYSTEM = ROOT / "batocera" / "art" / "system"
# The trophy's own units (see TROPHY): handles to x = +-23, rim at y = -40, base to y = 26,
# with room round it for the outline and the glow.
VIEW = (-34, -50, 68, 86)
UNIT_PX = 1.6     # CSS pixels per trophy unit, as on the cabinet, so its outlines keep their weight
SCALE = 7         # device pixels per CSS pixel: the picture is drawn this much bigger
TROPHY_PX = 540   # the winner screens' picture (static/trophy.png): this tall, cropped tight

PAGE = """<!doctype html><html><head><style>
html, body {{ margin: 0; background: transparent; }}
svg {{ display: block; filter: drop-shadow(0 0 6px rgba(255, 200, 90, .45)) drop-shadow(0 2px 3px rgba(0, 0, 0, .6)); }}
</style></head><body>
<svg id="t" viewBox="{view}" width="{w}" height="{h}"></svg>
<script type="module">
  import {{ TROPHY }} from "/static/cabinet.js";
  document.getElementById("t").innerHTML = TROPHY;
  document.title = "drawn";
</script></body></html>"""


def render(browser: Browser, url: str) -> Image.Image:
    w, h = round(VIEW[2] * UNIT_PX), round(VIEW[3] * UNIT_PX)
    page = browser.new_phone(url)
    b, s = browser, page.session
    b.call("Emulation.setDeviceMetricsOverride", s, width=w, height=h, deviceScaleFactor=SCALE, mobile=False)
    b.call("Emulation.setDefaultBackgroundColorOverride", s, color={"r": 0, "g": 0, "b": 0, "a": 0})
    time.sleep(1)
    frame = b.call("Page.getFrameTree", s)["frameTree"]["frame"]["id"]
    b.call("Page.setDocumentContent", s, frameId=frame, html=PAGE.format(view=" ".join(map(str, VIEW)), w=w, h=h))
    for _ in range(50):
        if page.js("document.title") == "drawn":
            break
        time.sleep(0.1)
    else:
        raise RuntimeError("the trophy didn't draw: is static/cabinet.js loading?")
    time.sleep(0.3)
    shot = b.call("Page.captureScreenshot", s, format="png")["data"]
    return Image.open(io.BytesIO(base64.b64decode(shot))).convert("RGBA")


def main() -> int:
    tmp = Path(tempfile.mkdtemp())
    (tmp / "data").mkdir()
    server = Server(free_port(), tmp / "data")
    server.start()
    browser = Browser("chromium", free_port(), tmp)
    try:
        cup = render(browser, f"http://127.0.0.1:{server.port}/static/styles.css")   # any page there, for /static
    finally:
        browser.close()
        server.stop()
    cup = cup.crop(cup.getbbox())
    # The sizes the one4all4one theme's system art uses (as Ports' art does).
    fit(cup, 431, 800).save(SYSTEM / "character.png", optimize=True)
    fit(cup, 617, 278).save(SYSTEM / "hardware.png", optimize=True)
    cup.resize((round(cup.width * TROPHY_PX / cup.height), TROPHY_PX), Image.LANCZOS).save(ROOT / "static" / "trophy.png", optimize=True)
    print("trophy art written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
