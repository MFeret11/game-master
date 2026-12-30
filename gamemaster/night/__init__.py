"""The party night: players, teams, rounds, challenges, breaks and the final (SPEC §5).

The night is one document (a dict, saved as JSON; migrations/014_night.sql). Every tap
on the tablet or a phone is an action here: it changes the document and saves it, with
the copy before kept for Undo. The screens draw whatever view() returns.

    lobby     who's here
    plan      how many rounds and in what order, which kinds of match, how teams are picked
    captains  the TV draws the captains          * the TV puts on a show, then says it's
    draft     captains take turns picking          done (action "drawn"); Skip does the same
    dealing   or: the TV deals the teams         *
    teams     team names, number of rounds
    call      someone is called up to roll
    group     the TV draws the group game        *
    group_play  it's being played
    games     the TV draws the round's games     *
    veto      the room may throw one out
    names     the TV deals the players, judges   *
    ready     stand-ins and re-rolls
    play      half of the matches are on, winners come in. Then the players and the
              judges trade places: ready and play again
    rest      a break, with a countdown
    awards    after the last round, the TV hands them out  *
    finalists the TV brings them up              *
    final_pick, final_play, end

Each action says which step of the night it was tapped on ("at"). If the night has moved
on since, it is refused: a double tap, or two phones at once, can't skip a step.

Where things are:
    document.py    the saved night, and the questions every step asks about it
    actions.py     the table of actions, doing one, and Undo
    people.py      the players, any time of the night
    setup.py       the plan, captains and the draft, team names
    rounds.py      from round to round: the group game, the break
    matches.py     a round of challenges, from the draw to the winners
    draw.py        the draw's rules: who plays what (no database)
    spotlight.py   one match has the whole TV
    final.py       the awards and the final
    view.py        what the screens are sent
    games_list.py  the games in the hat, read from YAML
    our_games.py   Household Quarrel, Peril and the Cabinet, opened from the night
    routes.py      /api/night
"""

from .actions import act
from .document import current, start_new
from .rounds import SONG_SECONDS
from .view import ballots, being_counted, secret, view

__all__ = ["SONG_SECONDS", "act", "ballots", "being_counted", "current", "secret", "start_new", "view"]
