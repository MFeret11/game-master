"""Draws Challenge Casino's art for the Batocera menu: its picture, thumbnail and logo.

    uv run --with pillow python tools/casino_art.py

The menu shows the picture full screen while the casino loads, so it's drawn at
the TV's own size (1920 x 1080). It's the casino itself: the page's own styles
(static/styles.css) and fonts, rendered in headless Chromium, so the art always
matches the machine on the TV. Writes into batocera/art/games/ (roulette-*.png,
the names the menu's gamelist uses).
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
from smoke import ROOT, Browser, Server, free_port  # noqa: E402

GAMES = ROOT / "batocera" / "art" / "games"
WIDTH, HEIGHT = 1920, 1080
THUMB = (640, 360)
LOGO_BOX = (800, 300)   # the menu's logo (marquee) space

TITLE = ("Challenge", "Casino")
TAGLINE = "Challenge your foes"
# What the reels show, top to bottom; the middle row is on the payline.
REELS = [
    ["Free-for-all", "2 v 2", "1 v 1", "Free-for-all", "2 v 2"],
    ["Puzzle", "Racing", "Sports", "Brawlers", "Shooters"],
    ["Tennis", "Hockey", "Football", "Soccer", "Basketball"],
]
SIGN_BULBS = (14, 5)   # bulbs along the sign's top and side edges

# Sizes for a still picture, in place of the page's (the machine is smaller here,
# to share the screen with the title). Every bulb holds still, every third one lit.
ART_CSS = """
body.rl { margin: 0; }
.art { position: fixed; inset: 0; display: flex; align-items: center; justify-content: space-between; padding: 0 8.5vw 0 4.5vw; }
.art-left { display: flex; flex-direction: column; align-items: center; gap: 3.4vh; }
.art-left .gm { width: 22vw; filter: drop-shadow(0 .6vh 1.2vh rgba(0,0,0,.6)); }
.art .rl-marquee { margin: 0; padding: 4vh 3.4vw 3.6vh; border-radius: 2.4vh; }
.art .rl-bulbs { inset: 1.3vh; }
.art .rl-bulb { width: 1.2vh; height: 1.2vh; margin: -.6vh 0 0 -.6vh; animation-play-state: paused; }
.art .rl-title { font-size: 8.2vh; line-height: 1.1; }
.art-tag { margin: 0; padding: 1.1vh 1.4vw; font-family: var(--reel-font); font-size: 3.2vh; letter-spacing: .32em;
  text-transform: uppercase; color: var(--brass-light);
  border-top: .25vh solid rgba(195,160,90,.6); border-bottom: .25vh solid rgba(195,160,90,.6); }
.art .rl-machine { --row: 10.4vh; --reel-0: 10.5vw; --reel-1: 12.5vw; --reel-2: 14vw; padding: 3vh 1.8vw 4vh; }
.art .rl-row { font-size: 3.4vh; letter-spacing: .08em; padding: 0 .4vw; white-space: nowrap; }
.art .rl-row.in-bar span::before, .art .rl-row.in-bar span::after { margin: 0 .5em; }
.art .rl-reel[data-reel="0"] .rl-row { font-size: 2.9vh; letter-spacing: .05em; }
.art .rl-reel:not(.active) { filter: none; }
.art .rl-reel:not(.active) .rl-bar { border-color: var(--brass); }
"""

LOGO_CSS = """
html, body { background: transparent !important; margin: 0; }
.logo { display: inline-flex; flex-direction: column; align-items: center; gap: 18px; padding: 30px; }
.logo img { width: 620px; }
.logo h1 { margin: 0; font-family: var(--sign-font); font-weight: 700; font-size: 150px; line-height: 1.05; text-align: center;
  letter-spacing: .1em; text-transform: uppercase; color: var(--cream); white-space: nowrap;
  text-shadow: 0 5px 0 #1a0708, 0 0 10px rgba(0,0,0,.9), 0 0 28px rgba(0,0,0,.7); }
"""


def bulbs(across: int, down: int) -> str:
    """The sign's bulbs, the way the page places them (bulbs() in static/roulette.js)."""
    spots = ([((i + 0.5) / across, 0) for i in range(across)] + [(1, (i + 0.5) / down) for i in range(down)]
             + [(1 - (i + 0.5) / across, 1) for i in range(across)] + [(0, 1 - (i + 0.5) / down) for i in range(down)])
    return "".join(f'<span class="rl-bulb b{i % 3}" style="left: {x * 100}%; top: {y * 100}%"></span>'
                   for i, (x, y) in enumerate(spots))


def reel(k: int, names: list[str]) -> str:
    rows = "".join(
        f'<div class="rl-row{" in-bar" if i == 2 else ""}" '
        f'style="top: calc(var(--row) * {i}); opacity: {max(0.25, 1 - abs(i - 2) * 0.28)}"><span>{n}</span></div>'
        for i, n in enumerate(names))
    active = " active" if k == len(REELS) - 1 else ""
    return (f'<div class="rl-reel{active}" data-reel="{k}"><div class="rl-reel-rows">{rows}</div>'
            '<div class="rl-bar"></div><div class="rl-arrow l"></div><div class="rl-arrow r"></div></div>')


def picture_html() -> str:
    reels = "".join(reel(k, names) for k, names in enumerate(REELS))
    return f"""<!doctype html><html><head><link rel="stylesheet" href="/static/styles.css">
<style>{ART_CSS}</style></head><body class="rl"><div class="art">
  <div class="art-left">
    <img class="gm" src="/static/title/game-master.png" alt="">
    <div class="rl-marquee"><div class="rl-bulbs">{bulbs(*SIGN_BULBS)}</div>
      <h1 class="rl-title">{TITLE[0]}<br>{TITLE[1]}</h1></div>
    <p class="art-tag">{TAGLINE}</p>
  </div>
  <div class="rl-machine"><div class="rl-reels">{reels}</div>
    <div class="rl-lever"><div class="rl-lever-arm"><div class="rl-lever-knob"></div></div><div class="rl-lever-base"></div></div>
  </div>
</div></body></html>"""


def logo_html() -> str:
    return f"""<!doctype html><html><head><link rel="stylesheet" href="/static/styles.css">
<style>{LOGO_CSS}</style></head><body class="rl" style="background: transparent">
<div class="logo"><img src="/static/title/game-master.png" alt=""><h1>{TITLE[0]}<br>{TITLE[1]}</h1></div></body></html>"""


def render(browser: Browser, url: str, html: str, size: tuple[int, int], clear: bool) -> Image.Image:
    page = browser.new_phone(url)
    b, s = browser, page.session
    b.call("Emulation.setDeviceMetricsOverride", s, width=size[0], height=size[1], deviceScaleFactor=1, mobile=False)
    if clear:
        b.call("Emulation.setDefaultBackgroundColorOverride", s, color={"r": 0, "g": 0, "b": 0, "a": 0})
    time.sleep(2)
    frame = b.call("Page.getFrameTree", s)["frameTree"]["frame"]["id"]
    b.call("Page.setDocumentContent", s, frameId=frame, html=html)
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
