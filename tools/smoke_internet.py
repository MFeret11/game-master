"""A guest's phone coming in the way the internet does, through the front door, in headless Chromium:

    uv run python tools/smoke_internet.py [--shots folder]

Nothing leaves this machine: a stand-in for cloudflared gives the door's own address.
"""

from __future__ import annotations

import json
import sys
import tempfile
import urllib.request
from pathlib import Path

from smoke import Page, Server, find_chromium, free_port, ok, options, running, wait_for

STAND_IN = """#!{python}
import sys, time
print(sys.argv[-1].replace("127.0.0.1", "localhost"), file=sys.stderr)
print("Registered tunnel connection", file=sys.stderr, flush=True)
time.sleep(600)
"""
# The app, taking the stand-in's address for a real one, and writing down what the codes say.
APP = """
import re
from pathlib import Path
from gamemaster import tunnel
from gamemaster.__main__ import main
tunnel.ADDRESS, tunnel.SETTLE_SECONDS, tunnel.CHECK_SECONDS = re.compile(r"http://localhost:\\d+"), .2, .5
link = tunnel.Tunnel.link
def written_down(self, to):
    found = link(self, to)
    Path({codes!r}, to).write_text(found or "")
    return found
tunnel.Tunnel.link = written_down
main()
"""


def main() -> int:
    shots, chromium = options(sys.argv[1:])
    with tempfile.TemporaryDirectory(prefix="gm-", ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        (codes := folder / "codes").mkdir()
        (stand_in := folder / "cloudflared").write_text(STAND_IN.format(python=sys.executable))
        stand_in.chmod(0o755)
        server = Server(free_port(), folder / "data", {"GM_INTERNET": "1", "GM_CLOUDFLARED": str(stand_in)},
                        ["-c", APP.format(codes=str(codes))])
        with running(server, find_chromium(chromium), folder) as browser:
            play(server, browser, codes, shots)
    print("\nAll good.")
    return 0


def play(server: Server, browser, codes: Path, shots: Path | None) -> None:
    def act(what: str, **body) -> None:
        urllib.request.urlopen(urllib.request.Request(f"{server.base}/api/{what}", json.dumps(body).encode(), {"Content-Type": "application/json"}))

    act("survey", action="new")
    tv = Page(browser, f"{server.base}/survey", 1600, 900, mobile=False)
    tv.wait_text("Press any button")
    tv.key("Enter")
    tv.wait_text("Players: scan this")
    code = codes / "survey-buzz"
    wait_for(lambda: code.exists() and code.read_text(), "the TV to draw a code for the internet")
    if shots:
        (shots / "internet-tv.png").write_bytes(tv.picture())
    ok("the TV changed its code to the one for the internet by itself")

    address = code.read_text()
    stranger = Page(browser, address.split("/join/")[0] + "/buzz")
    stranger.wait_text("Scan the code on the TV to join")
    stranger.close()
    phone = Page(browser, address)
    phone.wait_text("Which team are you on?")
    phone.click("document.querySelector('.buzz-pick')")
    tv.wait_text("1 phone")
    assert not phone.errors() and not tv.errors(), phone.errors() + tv.errors()
    ok("a phone with the code buzzes from there; one without it was turned away")


if __name__ == "__main__":
    sys.exit(main())
