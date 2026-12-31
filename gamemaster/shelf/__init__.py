"""The shelf: Gamemaster picks the games and helps run them. People keep the score.

It does three things, on the TV (/shelf) and on the tablet next to it (/host):

    the games list    what there is to play, what it needs, who can play it
    Find Your Rival   closest matches pair up, and each pair is split between Red and Blue
    the draw          a game for the whole room, a split round, or three for the finale to pick
                      from. A split round says who plays whom, rivals against each other.
                      Then a game's box opens on the TV: the rule, the supplies, a timer.

The rule for anything added here: guests play, the app keeps up. It never asks who won.
If someone wants the score or a match written down they can tap it, and nothing depends on it.

Where things are:
    games.py    the games list, read from and saved to a YAML file
    teams.py    the players, the rivals, the split, who plays whom
    draw.py     choosing games for a round (no database)
    tonight.py  the saved evening: every tap is an action there, with Undo
    routes.py   /api/shelf
"""

from .games import GamesList
from .tonight import act, forget_game, open_page, rename_game, view

__all__ = ["GamesList", "act", "forget_game", "open_page", "rename_game", "view"]
