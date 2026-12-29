"""The games in the hat: read from a YAML file and checked (SPEC §5.2).

The repo ships a generic list in games/starter.yaml. A group's own list goes in
data/games.yaml, which is never committed; if that file exists, it's used instead.
A new night starts with the whole list. Games added during a party stay with that night.

Check a file:

    uv run python -m gamemaster.night check data/games.yaml
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, ValidationError, model_validator

from ..party import ActionError
from .draw import KINDS

NAME_MAX, RULE_MAX = 28, 60    # what fits on the TV


class Game(BaseModel, extra="forbid"):
    name: str = Field(min_length=1, max_length=NAME_MAX)
    rule: str = Field("", max_length=RULE_MAX)

    # A group game: the whole room, team against team.
    group: bool = False
    sides: Literal[2] | None = None        # it only works with two sides (with 3 or 4 teams the room is split)
    opener: bool = False                   # played in round 1

    # A challenge: a few people, while the others watch.
    play: list[Literal[KINDS]] = []        # which kinds of match suit it
    judged: bool = False                   # three judges vote, instead of someone clearly winning
    when: Literal["early", "late", ""] = ""

    # Our own games, which open on the TV.
    opens: Literal["peril", "survey", "roulette", ""] = ""

    # Where to play it, and the numbered bag with what it needs, if you packed one.
    place: str = ""
    bag: int | None = None

    # What it gets when it has the whole TV: a prompt for everyone, one only the tablet
    # shows (an answer, a word to act out), a timer in seconds.
    show: list[str] = []
    secret: list[str] = []
    seconds: int | None = Field(None, ge=5, le=900)
    makes: Literal["division", ""] = ""    # a prompt made up on the spot (spotlight.MAKERS)

    @model_validator(mode="after")
    def _consistent(self) -> "Game":
        if self.group and self.play:
            raise ValueError("a group game has no 'play': the teams play it")
        if not self.group and not self.play:
            raise ValueError(f"needs 'play' (any of {', '.join(KINDS)}), or 'group: true'")
        if not self.group and (self.sides or self.opener):
            raise ValueError("'sides' and 'opener' are for group games")
        if len(self.play) != len(set(self.play)):
            raise ValueError("each kind can only be listed once")
        return self


def own_or_starter(data_dir: Path, starter: Path) -> Path:
    own = data_dir / "games.yaml"
    return own if own.exists() else starter


def read_file(path: str | Path) -> list[dict]:
    """The games in a file, as plain dicts. Raises ValueError with readable messages."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or []
    if not isinstance(raw, list):
        raise ValueError(f"{path}: expected a list of games")
    games, problems, seen = [], [], set()
    for i, item in enumerate(raw, start=1):
        label = item.get("name", f"game #{i}") if isinstance(item, dict) else f"game #{i}"
        try:
            game = Game.model_validate(item)
        except ValidationError as err:
            problems += [f"{label}: {'.'.join(str(p) for p in e['loc']) or 'game'}: {e['msg']}" for e in err.errors()]
            continue
        if game.name.casefold() in seen:
            problems.append(f"{game.name}: listed twice")
        seen.add(game.name.casefold())
        games.append({**game.model_dump(), "used": False})
    if not problems and not any(g["group"] for g in games):
        problems.append("needs at least one group game")
    if not problems and all(g["group"] for g in games):
        problems.append("needs some challenges, not only group games")
    if problems:
        raise ValueError(f"{path}:\n  " + "\n  ".join(problems))
    return games


def add_game(night: dict, name="", rule="", play=None, judged=False, group=False) -> None:
    """A game someone thought of tonight: in the hat until the night is over."""
    name, rule = " ".join((name or "").split())[:NAME_MAX], " ".join((rule or "").split())[:RULE_MAX]
    if not name:
        raise ActionError("What's it called?", "bad_name")
    if any(g["name"].casefold() == name.casefold() for g in night["challenges"] + night["group_games"]):
        raise ActionError(f"{name} is in the hat already.", "name_taken")
    kinds = [k for k in KINDS if k in (play or [])]
    if not group and not kinds:
        raise ActionError("Pick at least one kind of match.", "no_kind")
    game = {"name": name, "rule": rule, "group": bool(group), "sides": None, "opener": False, "play": [] if group else kinds,
            "judged": bool(judged), "when": "", "opens": "", "place": "", "bag": None, "show": [], "secret": [],
            "seconds": None, "makes": "", "used": False}
    night["group_games" if group else "challenges"].append(game)
