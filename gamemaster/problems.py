"""The problem log: what to read when something went wrong at the party (problems.log in the data folder).

One line for each page opened, each screen that connected or left, and each error on a page or in
the server. A phone that opened a page but never connected got that far and no further; one that
isn't in here at all never reached this machine (the wrong Wi-Fi, or an old address).

It stays on this machine, and it's kept small: the oldest lines go.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from fastapi import APIRouter, Request
from pydantic import BaseModel
from starlette.requests import HTTPConnection

from .netinfo import on_console

FILE = "problems.log"
MAX_BYTES = 300_000      # then it starts a new file, and keeps the last one as problems.log.1
MAX_WORDS = 500          # of anything a page or a browser says about itself


class PageProblem(BaseModel):
    page: str = ""
    problem: str


class Problems:
    def __init__(self, data_dir: Path):
        self.log = logging.Logger("gamemaster.problems")   # its own, so two servers (the tests) don't share one
        handler = RotatingFileHandler(data_dir / FILE, maxBytes=MAX_BYTES, backupCount=1, encoding="utf-8", delay=True)
        handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%Y-%m-%d %H:%M:%S"))
        self.log.addHandler(handler)

    def close(self) -> None:
        for handler in self.log.handlers:
            handler.close()

    def note(self, what: str, who: HTTPConnection | None = None) -> None:
        self.log.info("%s%s", one_line(what), f"  [{device(who)}]" if who else "")

    def crashed(self, request: Request, err: Exception) -> None:
        self.log.error("the server failed on %s %s  [%s]", request.method, one_line(request.url.path), device(request),
                       exc_info=err)


def one_line(words: str) -> str:
    """Words from a phone, safe in the log: a line break can't make up a line of its own."""
    return " ".join("".join(c if c.isprintable() else " " for c in words[:MAX_WORDS]).split())


def device(who: HTTPConnection) -> str:
    """Which one: its address, the address it used for us, and its browser."""
    host = "the console" if on_console(who) else who.client.host if who.client else "?"
    return one_line(f"{host} to {who.headers.get('host', '?')}, {who.headers.get('user-agent', 'no browser')}")


def routes(problems: Problems) -> APIRouter:
    router = APIRouter()

    @router.post("/api/problem")
    async def problem(said: PageProblem, request: Request):
        """From static/shared/problems.js: an error on a page."""
        problems.note(f"error on {said.page}: {said.problem}", request)
        return {"ok": True}

    return router
