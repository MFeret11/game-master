"""Household Quarrel: two teams guess the most popular answers to a survey question.

The questions are real survey answers: games/survey.yaml (from a research survey),
plus a group's own data/survey.yaml if there is one (see load_questions).

A game is a few rounds, one question each:

    face-off   one player from each team at the front; the judge reads the
               question out, then puts it on the TV (show_question), which also
               shows the judge the answers. The first
               to buzz answers, even mid-question. The #1 answer wins the face-off on
               the spot; anything else, and the other player answers: the
               higher answer on the board wins. Both miss, and the next pair
               comes up to buzz. The judge puts up each answer (or a miss);
               the app decides who won.
    choose     the face-off winner plays the board or passes it to the other team.
    play       that team guesses one at a time. Each right answer goes up and
               its points go in the bank; a wrong one is a strike.
    steal      after STRIKES_TO_STEAL strikes the other team talks it over and
               gets ONE guess: on the board, they take the bank (the steal
               answer itself adds nothing); a miss, and the team that played
               keeps it.
    over       the bank (times the round's multiplier) goes to the winner. The
               judge can still put up the answers nobody got, for no points.

The last rounds count double and triple (MULTIPLIERS), or double and quadruple in the
longest game (LONG_GAME_FINALE), and get questions worth the most points. After the last round the
team with the most points wins. A tie goes to sudden death: one more question,
a face-off only, where just the #1 answer counts; the team that says it takes
its points times SUDDEN_DEATH_MULTIPLIER.

Nothing about a round is stored but its moves (survey_move) and whether its
question has been shown: the state is replayed from the moves, so undo is
deleting the last one (a question already shown stays up). Every action is one
transaction that bumps the party version (via party.log_event), so every screen
redraws and a restart loses nothing.

Where things are:
    questions.py  the question bank, read and checked
    round.py      a round's rules, replayed from its moves (no database)
    game.py       setting up, playing a round, from round to round
    undo.py       the judge's Undo
    view.py       what the screens are sent
    store.py      reading and writing the rows
    routes.py     /api/survey
"""

from .game import (buzz, finish_early, fix_score, new_game, next_names, next_round, rename_team, reveal, reveal_rest,
                   set_rounds, show_question, start, strike, swap_question, take_control)
from .questions import Question, load_bank, load_questions
from .store import current_game, scores, teams
from .undo import undo
from .view import card, view
