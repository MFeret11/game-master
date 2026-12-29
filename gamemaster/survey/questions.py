"""Household Quarrel's question bank: read from YAML and checked.

The repo's questions are in games/survey.yaml; a group's own go in data/survey.yaml.

Check a file:

    uv run python -m gamemaster.survey check games/survey.yaml
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator

from ..paths import GAMES
from .round import ROUND_CHOICES

MIN_ANSWERS, MAX_ANSWERS = 4, 8        # the board has 8 slots
BANK_FILE = GAMES / "survey.yaml"               # the repo's questions, always in play
OWN_FILE = "survey.yaml"                         # a group's extra questions, in the data folder


class Question(BaseModel, extra="forbid"):
    question: str = Field(min_length=5)
    answers: dict[str, int]

    @field_validator("answers")
    @classmethod
    def _check_answers(cls, answers: dict[str, int]) -> dict[str, int]:
        if not MIN_ANSWERS <= len(answers) <= MAX_ANSWERS:
            raise ValueError(f"needs {MIN_ANSWERS} to {MAX_ANSWERS} answers")
        points = list(answers.values())
        if any(p < 1 for p in points) or sum(points) > 100:
            raise ValueError("points are out of 100: each at least 1, all of them 100 at most")
        if points != sorted(points, reverse=True):
            raise ValueError("list answers from the most points to the least")
        return answers


def load_bank(path: str | Path, enough: int = max(ROUND_CHOICES) + 1) -> list[Question]:
    """Read and check a question file. Raises ValueError saying what's wrong."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or []
    if not isinstance(raw, list):
        raise ValueError(f"{path}: should be a list of questions")
    bank, seen = [], set()
    for n, item in enumerate(raw, start=1):
        try:
            q = Question.model_validate(item)
        except ValidationError as err:
            first = err.errors()[0]
            where = ".".join(str(p) for p in first["loc"])
            raise ValueError(f"{path}: question {n} ({where}): {first['msg']}") from None
        key = q.question.casefold()
        if key in seen:
            raise ValueError(f"{path}: question {n} is a repeat: {q.question}")
        seen.add(key)
        bank.append(q)
    # By default a file must hold the longest game, plus a sudden-death question.
    if len(bank) < enough:
        raise ValueError(f"{path}: needs at least {enough} questions")
    return bank


def load_questions(data_dir: str | Path) -> list[Question]:
    """Every question the game draws from: a group's own (if any) plus the repo's, no repeats."""
    own = Path(data_dir) / OWN_FILE
    bank = load_bank(own, enough=0) if own.exists() else []
    seen = {q.question.casefold() for q in bank}
    return bank + [q for q in load_bank(BANK_FILE) if q.question.casefold() not in seen]
