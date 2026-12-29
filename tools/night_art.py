"""Game Night's pictures for the Batocera menu, from the app itself: a wave of challenges on
the TV page, with made-up names, and the name as a painted sign.

Usage:  uv run --with pillow python tools/night_art.py [path/to/chromium]
Writes batocera/art/games/night-{image,thumb,marquee}.png.
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke import Browser, Page, Server, free_port, options  # noqa: E402
from smoke_night import NAMES  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "batocera" / "art" / "games"
MATCHES = 3        # as many as fill the screen nicely
SIGN = """<body style="margin:0;display:grid;place-items:center;height:300px;background:transparent">
<b style="font:150px/1 'Alfa Slab One';color:#ffc45c;-webkit-text-stroke:3px #0e1726;text-shadow:7px 7px 0 #c8363d;white-space:nowrap;transform:scale(.82)">Game Night</b></body>"""


def main() -> None:
    _, chromium = options(sys.argv[1:])
    with tempfile.TemporaryDirectory(prefix="gm-art-", ignore_cleanup_errors=True) as tmp:
        server = Server(free_port(), Path(tmp) / "data")
        server.start()
        browser = Browser(chromium, free_port(), Path(tmp))
        base = server.base

        def night(action, **args):
            urllib.request.urlopen(urllib.request.Request(f"{base}/api/night", json.dumps({"action": action, **args}).encode(),
                                                          {"Content-Type": "application/json"}))

        def picture(page) -> Image.Image:
            return Image.open(io.BytesIO(page.picture()))

        try:
            tv = Page(browser, f"{base}/tv", 1920, 1080, mobile=False)
            tv.wait_text("Who's here")
            for name in [*NAMES, "Lee", "Noel", "Pat", "Shay"]:
                night("add_player", name=name)
            for action in ("captains", "drawn", "draft_rest", "start"):
                night(action)
            night("choose_group", name="Charades")
            night("side_won", side=0)
            night("call_back", song=1)
            tv.wait_text("come roll", timeout=30)
            while True:
                night("roll")
                night("drawn")
                night("names")
                night("drawn")
                time.sleep(1)
                if tv.js("document.querySelectorAll('.nt-row').length") == MATCHES:
                    break
                night("undo")
                night("undo")
            image = picture(tv).convert("RGB")
            image.save(OUT / "night-image.png")
            image.resize((640, 360), Image.LANCZOS).save(OUT / "night-thumb.png")
            tv.js(f"document.body.outerHTML = {json.dumps(SIGN)}; document.documentElement.style.background = 'transparent'")
            time.sleep(1)
            browser.call("Emulation.setDefaultBackgroundColorOverride", tv.session, color={"r": 0, "g": 0, "b": 0, "a": 0})
            sign = picture(tv).convert("RGBA")
            sign = sign.crop(sign.getbbox())
            sign.thumbnail((800, 300), Image.LANCZOS)
            canvas = Image.new("RGBA", (800, 300))
            canvas.paste(sign, ((800 - sign.width) // 2, (300 - sign.height) // 2))
            canvas.save(OUT / "night-marquee.png")
        finally:
            browser.close()
            server.stop()


if __name__ == "__main__":
    main()
