"""The spotlight: one match has the whole TV, with a prompt, a timer, and a secret for the tablet."""

from __future__ import annotations

from .. import clock
from .document import rng
from .matches import unsettled


def _division() -> tuple[str, str]:
    divisor, answer = rng.randint(6, 19), rng.randint(12, 79)
    return f"{divisor * answer} ÷ {divisor}", str(answer)


MAKERS = {"division": _division}


def _prompt(game: dict, last: dict | None = None) -> dict:
    """What a game shows: a prompt, a secret for the tablet, a timer. Not the last one again, if there's a choice."""
    if game["makes"]:
        show, secret = MAKERS[game["makes"]]()
    else:
        def pick(options: list[str], used) -> str | None:
            return rng.choice([o for o in options if o != used] or options) if options else None
        show, secret = pick(game["show"], (last or {}).get("show")), pick(game["secret"], (last or {}).get("secret"))
    return {"show": show, "secret": secret, "seconds": game["seconds"], "left": game["seconds"], "until": None}


def give_tv(night, match=None):
    m = unsettled(night, match)
    night["spot"] = {"match": match, "n": 1, **_prompt(m["game"])}


def another(night):
    if night["spot"]:
        game = night["matches"][night["spot"]["match"]]["game"]
        night["spot"] = {"match": night["spot"]["match"], "n": night["spot"]["n"] + 1, **_prompt(game, night["spot"])}


def timer(night):
    """Start it, or stop it. Once it has run out, start over."""
    spot = night["spot"]
    if not spot or not spot["seconds"]:
        return
    if spot["until"]:
        spot["left"], spot["until"] = max(0, round(spot["until"] - clock.now())), None
        if spot["left"]:
            return
    spot["left"] = spot["left"] or spot["seconds"]
    spot["until"] = clock.now() + spot["left"]


def back_to_board(night):
    night["spot"] = None
