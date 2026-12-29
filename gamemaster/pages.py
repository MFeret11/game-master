"""The HTML of a page, made ready to send."""

from __future__ import annotations

import functools
import re

from fastapi.responses import HTMLResponse

from .paths import STATIC

IMPORT = re.compile(r'^(?:import|export)\b[^;"]*"(/static/[^"]+\.js)"', re.MULTILINE)
TEXT_FONT = "/static/fonts/NunitoSans.woff2"   # every page's words are in it (shared/base.css)


def static_version() -> str:
    """Changes whenever any file in static/ changes (an update to the app)."""
    newest = max(f.stat().st_mtime_ns for f in STATIC.rglob("*") if f.is_file())
    return format(newest, "x")


@functools.cache
def scripts_behind(entry: str) -> list[str]:
    """Every script that a page's own script needs, however deep."""
    found, to_read = [], [entry]
    while to_read:
        for script in IMPORT.findall((STATIC.parent / to_read.pop().lstrip("/")).read_text(encoding="utf-8")):
            if script != entry and script not in found:
                found.append(script)
                to_read.append(script)
    return found


def html_page(name: str, version: str) -> HTMLResponse:
    """A page from static/, with two things added:

    ?v=version on its stylesheets and its script, so a phone that kept last version's copies
    has to fetch the new ones (a normal reload doesn't re-check them).

    What it will need, named up front. A browser only finds out about a script once it has read
    the one that asks for it, which over Wi-Fi is one more wait each time; this way it fetches
    them all together.
    """
    html = (STATIC / name).read_text(encoding="utf-8")
    needed = [script for entry in re.findall(r'<script type="module" src="([^"]+)"', html) for script in scripts_behind(entry)]
    ahead = "".join(f'  <link rel="modulepreload" href="{script}">\n' for script in needed)
    ahead += f'  <link rel="preload" as="font" type="font/woff2" href="{TEXT_FONT}" crossorigin>\n'
    html = re.sub(r'((?:href|src)="/static/[^"?]+\.(?:css|js))"', rf'\1?v={version}"', html)
    html = html.replace("</head>", f"{ahead}</head>", 1)
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})
