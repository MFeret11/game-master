"""Draws Challenge Casino's art for the Batocera menu: its picture, thumbnail and logo.

    uv run --with pillow python tools/casino_art.py

The menu shows the picture full screen while the casino loads, so it's drawn at
the TV's own size (1920 x 1080). It's the casino itself: the arcade cabinet from
static/cabinet.js with the page's own styles and fonts, rendered in headless
Chromium, so the art always matches the machine on the TV. The logo is the
GAMEMASTER wordmark over the cabinet's CHALLENGE CASINO letter tiles. Writes into batocera/art/games/ (roulette-*.png,
the names the menu's gamelist uses).
"""

from __future__ import annotations

import base64
import io
import math
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke import ROOT, Browser, Server, free_port  # noqa: E402

GAMES = ROOT / "batocera" / "art" / "games"
WIDTH, HEIGHT = 1920, 1080
THUMB = (640, 360)
LOGO_BOX = (800, 300)   # the menu's logo (marquee) space

# What the reels show, around the payline, the way the casino lays out a drum
# (paintReel in static/roulette.js): each list runs from 3 rows above the bar to
# 3 below, and the middle name is on the payline. The last reel is the active one.
REELS = [
    ["1 v 1", "2 v 2", "Free-for-all", "1 v 1", "2 v 2", "Free-for-all", "1 v 1"],
    ["Brawlers", "Racing", "Shooters", "Sports", "Puzzle", "Minigames", "Brawlers"],
    ["Soccer", "Tennis", "Basketball", "Football", "Hockey", "Flying Disc", "Skateboarding"],
]
REEL_CURVE = 0.4   # as in static/roulette.js
LONG_NAME = 15     # characters; longer names get the smaller letters (static/roulette.js)

# A still picture: everything holds still, and the help line under the screen is empty.
ART_CSS = """
*, *::before, *::after { animation-play-state: paused !important; transition: none !important; }
/* No button help in a still picture, so the front strip keeps its fans all the way across. */
.rl-cab-art g[mask] { mask: none; }
"""

# The menu's logo: GAMEMASTER in its wordmark over the cabinet's own CHALLENGE CASINO
# letter tiles. --u is the cabinet's drawing unit (static/styles.css, "Cabinet").
LOGO_CSS = """
@font-face { font-family: "Krona One"; src: url(/static/fonts/KronaOne.ttf) format("truetype"); }
html, body { background: transparent !important; margin: 0; }
.logo { display: inline-flex; flex-direction: column; align-items: center; gap: 26px; padding: 40px; --u: 2.1px; }
.logo .rl-letters { position: relative; left: auto; top: auto; transform: none; }
.wordmark { font-family: "Krona One", sans-serif; font-size: 80px; line-height: 1.15; letter-spacing: .12em;
  margin-right: -.12em; white-space: nowrap; color: transparent;
  background: linear-gradient(180deg, #fff 0%, #fff 35%, #eaf1fb 62%, #8fbfff 100%);
  -webkit-background-clip: text; background-clip: text;
  filter: drop-shadow(0 0 10px rgba(143,191,255,.45)) drop-shadow(0 2px 0 rgba(0,0,0,.6)); }
"""


def reel(k: int, names: list[str]) -> str:
    """One reel, drawn like paintReel: rows squashed and dimmed as the drum turns away."""
    mid = len(names) // 2
    rows = []
    for i, name in enumerate(names):
        off = i - mid
        angle = off * REEL_CURVE
        y, squash = math.sin(angle) / REEL_CURVE, math.cos(angle)
        cls = "rl-row" + (" in-bar" if off == 0 else "") + (" long" if len(name) > LONG_NAME else "")
        rows.append(f'<div class="{cls}" style="top: calc(var(--row) * {y + 2:.3f}); transform: scaleY({squash:.3f}); '
                    f'opacity: {0.3 + 0.7 * squash:.3f}; --w: {max(map(len, name.split()))}; --n: {len(name)}">'
                    f'<b><span>{name}</span></b></div>')   # --w, --n: as fitVars in roulette.js
    last = len(REELS) - 1
    state = " active" if k == last else " decided"   # the earlier reels are chosen, the last one is up
    return (f'<div class="rl-reel{state}" data-reel="{k}"><div class="rl-reel-rows">{"".join(rows)}</div>'
            '<div class="rl-bar"></div><div class="rl-arrow l"></div><div class="rl-arrow r"></div></div>')


def picture_html() -> str:
    """The casino as it opens on the TV: the cabinet from static/cabinet.js, reels in its screen."""
    reels = "".join(reel(k, names) for k, names in enumerate(REELS))
    return f"""<!doctype html><html><head><link rel="stylesheet" href="/static/styles.css">
<style>{ART_CSS}</style></head><body class="rl rl-cabinet"><div class="rl-dark"></div>
<main class="rl-main" id="main"></main><footer class="rl-help" id="help"></footer>
<script type="module">
import {{ h }} from "/static/live.js";
import {{ cabinet }} from "/static/cabinet.js";
const cab = cabinet(h);
cab.querySelector(".rl-cab-screen").innerHTML = `<div class="rl-reels">{reels}</div>`;
document.getElementById("main").append(cab);
document.body.dataset.drawn = "1";
</script></body></html>"""


def logo_html() -> str:
    tiles = "".join('<span class="rl-tile-gap"></span>' if ch == " " else f'<span class="rl-letter">{ch}</span>'
                    for ch in "CHALLENGE CASINO")
    return f"""<!doctype html><html><head><link rel="stylesheet" href="/static/styles.css">
<style>{LOGO_CSS}</style></head><body class="rl rl-cabinet" style="background: transparent">
<div class="logo"><div class="wordmark">GAMEMASTER</div><div class="rl-letters">{tiles}</div></div></body></html>"""


def render(browser: Browser, url: str, html: str, size: tuple[int, int], clear: bool) -> Image.Image:
    page = browser.new_phone(url)
    b, s = browser, page.session
    b.call("Emulation.setDeviceMetricsOverride", s, width=size[0], height=size[1], deviceScaleFactor=1, mobile=False)
    if clear:
        b.call("Emulation.setDefaultBackgroundColorOverride", s, color={"r": 0, "g": 0, "b": 0, "a": 0})
    time.sleep(2)
    frame = b.call("Page.getFrameTree", s)["frameTree"]["frame"]["id"]
    b.call("Page.setDocumentContent", s, frameId=frame, html=html)
    page.js("new Promise((go) => { const t0 = Date.now(); (function wait() { "
            "if (!document.querySelector('script[type=module]') || document.body.dataset.drawn || Date.now() - t0 > 5000) go(); "
            "else setTimeout(wait, 50); })(); })")
    page.js("Promise.all([document.fonts.ready, ...[...document.images].map((i) => i.decode().catch(() => 0))])"
            ".then(() => new Promise((go) => setTimeout(go, 500)))")
    shot = b.call("Page.captureScreenshot", s, format="png")["data"]
    return Image.open(io.BytesIO(base64.b64decode(shot))).convert("RGBA")


def fit(img: Image.Image, w: int, h: int) -> Image.Image:
    """Shrink to fit w x h, centered on clear."""
    k = min(w / img.width, h / img.height)
    small = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.alpha_composite(small, ((w - small.width) // 2, (h - small.height) // 2))
    return out


def main() -> int:
    tmp = Path(tempfile.mkdtemp())
    (tmp / "data").mkdir()
    server = Server(free_port(), tmp / "data")
    server.start()
    browser = Browser("chromium", free_port(), tmp)
    try:
        url = f"http://127.0.0.1:{server.port}/static/styles.css"   # any page there, for its /static links
        picture = render(browser, url, picture_html(), (WIDTH, HEIGHT), clear=False).convert("RGB")
        picture.save(GAMES / "roulette-image.png", optimize=True)
        picture.resize(THUMB, Image.LANCZOS).save(GAMES / "roulette-thumb.png", optimize=True)
        logo = render(browser, url, logo_html(), (1600, 800), clear=True)
        fit(logo.crop(logo.getbbox()), *LOGO_BOX).save(GAMES / "roulette-marquee.png", optimize=True)
    finally:
        browser.close()
        server.stop()
    print("casino art written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
