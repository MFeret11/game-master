"""Peril: two or more teams, one board, buzzers (SPEC §6).

It works on its own, from the menu, or opened from its box on the shelf (shelf/tonight.py): no
players needed, just teams named at the start. A team's number (1 to 6) is its color,
and every buzz and score refers to it; numbers can have gaps (Blue and Green are 1 and 3).

The judge runs all of it from a phone (/judge): a person who hosts and doesn't
play. The TV only shows the game, and the teams' controllers (or phones) buzz.

How a clue goes (the phases the screens see):
    reading   the judge reads the clue out from the phone; it isn't on the TV yet, the
              judge doesn't see the response, and there's no buzzing
    open      the judge opened the buzzers: the clue goes up, and they're live for BUZZ_SECONDS
    buzzed    one team rang in first and gives ONE answer out loud, with
              ANSWER_SECONDS on the clock (shown only: the judge decides).
              Right: the value, and the response goes up. Wrong: they lose it,
              and it's back to "open" for the teams that haven't missed (a
              steal). Once every team has missed, the response goes up.
    revealed  the response is on the TV; the judge goes back to the board

A Double Trouble starts at "wager" instead: the clue stays hidden while the judge
picks the team that plays it and enters their wager. Then it's read out like any clue,
and goes straight to "buzzed" for that team (no buzzers, no steal). Right or wrong is
worth the wager.

undo() always steps back exactly one thing the judge did (see undo_step in undo.py).

Every action is one transaction that bumps the party version (via party.log_event),
so every screen redraws and a restart loses nothing.

Where things are:
    clues.py    the quiz-show clues: downloading them, and what's fit for a party
    board.py    a new game: categories, difficulty, Double Troubles
    teams.py    adding, removing and renaming teams
    play.py     the board, clue by clue
    final.py    Final Peril
    undo.py     the judge's Undo
    view.py     what the screens are sent
    game.py     the lookups and limits the others share
    routes.py   /api/peril
"""

from .board import DEFAULT_DIFFICULTY, new_game, next_names, reroll, set_difficulty, set_double_troubles
from .final import reveal_final, score_final, show_final_clue, start_final
from .game import current_game, scores, teams
from .play import (back_to_board, buzz, double_trouble_wager, finish, fix_score, judge, open_buzzers, open_clue, reveal,
                   set_picker, skip, start)
from .teams import add_team, pick_teams, remove_team, rename_team
from .undo import undo
from .view import card, view
