"""The games list: a YAML file that can be edited by hand or from the tablet.

The repo ships a generic list, games/shelf.yaml. The first change made on the tablet saves the
whole list to data/shelf.yaml, which is never committed, and from then on that one is used.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator

from .. import yaml_file
from ..party import ActionError

ROOM = "room"                       # the whole room plays it, team against team
SIZES = ("1v1", "2v2", "3v3")       # or a few people do, in a split round
NAME_MAX, RULE_MAX, NEED_MAX = 28, 80, 40     # letters: what fits on a box
NEEDS_MAX = 6                       # lines of supplies: what fits in one
HEADER = "# The games on the shelf. Saved by the tablet; games/shelf.yaml explains what each line means.\n\n"


class Game(BaseModel, extra="forbid"):
    name: str = Field(min_length=1, max_length=NAME_MAX)
    rule: str = Field("", max_length=RULE_MAX)
    who: list[Literal["room", "1v1", "2v2", "3v3"]] = Field(min_length=1)
    needs: list[str] | None = Field(None, max_length=NEEDS_MAX)   # []: nothing. None: nobody has said yet
    seconds: int | None = Field(None, ge=5, le=3600)              # a timer
    judged: bool = False            # someone has to say who won
    finale: bool = False            # kept for the finale: never drawn before it
    opens: Literal["survey", "peril", "roulette", ""] = ""        # one of our own games, played on the TV

    @field_validator("name", "rule", mode="before")
    @classmethod
    def _one_line(cls, words):
        return " ".join(words.split()) if isinstance(words, str) else words

    @field_validator("who")
    @classmethod
    def _in_order(cls, who):
        return [w for w in (ROOM, *SIZES) if w in who]

    @field_validator("needs")
    @classmethod
    def _tidy(cls, needs):
        if needs is None:
            return None
        needs = [" ".join(line.split()) for line in needs if line.strip()]
        if any(len(line) > NEED_MAX for line in needs):
            raise ValueError(f"keep each thing it needs to {NEED_MAX} letters")
        return needs


def check(raw: dict) -> dict:
    """One game, checked. Raises ValueError with a message a person can use."""
    try:
        return Game.model_validate(raw).model_dump()
    except ValidationError as err:
        first = err.errors()[0]
        field = first["loc"][0] if first["loc"] else "game"
        raise ValueError(PLAIN.get((field, first["type"])) or f"{field}: {first['msg']}") from None


PLAIN = {
    ("name", "string_too_short"): "What's it called?",
    ("name", "string_too_long"): f"Keep the name to {NAME_MAX} letters.",
    ("rule", "string_too_long"): f"Keep the rule to {RULE_MAX} letters.",
    ("who", "too_short"): "Who can play it? Pick at least one.",
    ("needs", "too_long"): f"Only {NEEDS_MAX} lines of supplies fit in the box.",
}


def read_file(path: Path) -> list[dict]:
    try:
        raw = yaml_file.read(path) or []
    except yaml.YAMLError as err:
        raise ValueError(f"{path.name} isn't valid YAML: {err}") from None
    if not isinstance(raw, list):
        raise ValueError(f"{path.name}: expected a list of games")
    games, problems, seen = [], [], set()
    for number, item in enumerate(raw, start=1):
        label = item.get("name", f"game {number}") if isinstance(item, dict) else f"game {number}"
        try:
            game = check(item)
        except ValueError as err:
            problems.append(f"{label}: {err}")
            continue
        if game["name"].casefold() in seen:
            problems.append(f"{label}: listed twice")
        seen.add(game["name"].casefold())
        games.append(game)
    if problems:
        raise ValueError(f"{path.name}: " + "; ".join(problems))
    return games


class GamesList:
    """The list in use. Changes to the file are picked up by themselves."""

    def __init__(self, data_dir: Path, starter: Path):
        self.own, self.starter = data_dir / "shelf.yaml", starter
        self.problem = ""           # what's wrong with the file, if it can't be read; the last good list stays in use, or the starter
        self._games: list[dict] = []
        self._read = None           # the file, and when it was last changed, as of the last read

    def all(self) -> list[dict]:
        path = self.own if self.own.exists() else self.starter
        now = (path, path.stat().st_mtime_ns)
        if now != self._read:
            self._read = now
            try:
                self._games, self.problem = read_file(path), ""
            except ValueError as err:
                self.problem = str(err)
                self._games = self._games or read_file(self.starter)
        return self._games

    def save(self, raw: dict, old_name: str | None = None) -> dict:
        """Add a game, or change the one called old_name."""
        games = self._to_change()
        try:
            game = check(raw)
        except ValueError as err:
            raise ActionError(str(err), "bad_game") from None
        at = self._find(games, old_name) if old_name else None
        if any(g["name"].casefold() == game["name"].casefold() for i, g in enumerate(games) if i != at):
            raise ActionError(f"{game['name']} is on the list already.", "name_taken")
        if at is None:
            games.append(game)
        else:
            games[at] = game
        self._write(games)
        return game

    def remove(self, name: str) -> None:
        games = self._to_change()
        del games[self._find(games, name)]
        self._write(games)

    def _to_change(self) -> list[dict]:
        games = list(self.all())
        if self.problem:            # saving now would throw away what's in the file
            raise ActionError("The games file has a mistake in it. Fix that first.", "bad_file")
        return games

    @staticmethod
    def _find(games: list[dict], name: str | None) -> int:
        for i, game in enumerate(games):
            if game["name"] == name:
                return i
        raise ActionError("That game isn't on the list any more.", "no_game")

    def _write(self, games: list[dict]) -> None:
        """All of it, to a new file that then takes the old one's place: a power cut can't leave half a list."""
        blank = Game(name="-", who=[ROOM]).model_dump()
        short = [{k: v for k, v in g.items() if k in ("name", "who") or v != blank[k]} for g in games]
        text = HEADER + "\n".join(yaml.safe_dump([g], sort_keys=False, allow_unicode=True, width=200) for g in short)
        self.own.parent.mkdir(parents=True, exist_ok=True)
        half = self.own.with_suffix(".part")
        with half.open("w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        half.replace(self.own)
