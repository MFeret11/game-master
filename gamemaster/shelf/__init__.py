"""The shelf: Gamemaster picks the games and helps run them.

The evening, in three sentences: the first team to win four rounds takes the season. You get a
point each time your team wins a round, and each time you win your own match. The top two
from each team play off for the trophy.

It does three things, on the TV (/shelf) and on the tablet next to it (/host):

    the games list    what there is to play, what it needs, who can play it. People pick what
                      they want to play, or add their own: those are drawn first
    Find Your Rival   even matches pair up, and each pair is split between Red and Blue.
                      Anyone without a rival is drawn at random
    the draw          a game for the whole room, a split round (which says who plays whom,
                      someone new each time), or three to pick from for a playoff match.
                      Then a game's box opens on the TV: the rule, the supplies, a timer.

The rule for anything added here: guests play, the app keeps up. Writing down who won a round or
a match is up to them; it keeps everyone's points then, and nothing waits for it.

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
