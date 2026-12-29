"""The party night: players, teams, rounds, challenges, breaks and the final (SPEC §5).

The night is one document (a dict, saved as JSON; migrations/014_night.sql). Every tap
on the tablet or a phone is an action here: it changes the document and saves it, with
the copy before kept for Undo. The screens draw whatever view() returns.

    lobby     who's here, how many teams, who the captains are
    captains  the TV draws the captains          * the TV puts on a show, then says it's
    draft     captains take turns picking          done (action "drawn"); Skip does the same
    teams     team names, number of rounds
    call      someone is called up to roll
    group     the TV draws the group game        *
    group_play  it's being played
    games     the TV draws the wave's games      *
    veto      the room may throw one out
    names     the TV deals the players           *
    ready     stand-ins and re-rolls
    play      the wave is on, winners come in
    rest      a break, with a countdown
    awards    after the last round, the TV hands them out  *
    finalists the TV brings them up              *
    final_pick, final_play, end

Each action says which step of the night it was tapped on ("at"). If the night has moved
on since, it is refused: a double tap, or two phones at once, can't skip a step.
"""

from __future__ import annotations

import inspect
import json
import random
import sqlite3
import time
from collections import Counter

from . import draw
from .db import transaction
from .party import ActionError, _event, clean_name

rng = random.Random()

TEAM_COLORS = ("Blue", "Red", "Green", "Purple")   # a new team is named after its color (night.css)
TEAMS_MIN, TEAMS_MAX = 2, 4
TEAM_NAME_MAX, PLAYER_NAME_MAX = 16, 14   # what fits on the TV
ROUNDS, ROUNDS_MIN, ROUNDS_MAX = 10, 2, 20
PLAYERS_MIN = 6                 # two waves of three, the smallest that leaves three judges
CLOCK_SECONDS = 5 * 60          # a wave of challenges
BREAK_SECONDS = 10 * 60
MORE_SECONDS = 5 * 60           # "5 more minutes"
JINGLE_SECONDS = 10             # "Come sit down", at the end of a break: with the built-in jingle...
SONG_SECONDS = 30               # ...or with the group's own song (data/song.mp3)
LATE_ROUNDS = 2                 # late-night games come out this many rounds before the last
HIDDEN_ROUNDS = 1               # and the scores are hidden from here on
UNDO_MAX = 50

DRAWING = ("captains", "group", "games", "names", "awards", "finalists")
AFTER_DRAWING = {"captains": "draft", "group": "group_play", "games": "veto", "names": "ready",
                 "awards": "finalists", "finalists": "final_pick"}

# An award needs at least this much, and at most this many people sharing it, to be worth a moment.
STREAK_LEAST, DRY_LEAST, JUDGED_LEAST, STOOD_IN_LEAST = 2, 3, 2, 1
AWARD_SHARED_MOST = 3


# Making and saving a night ------------------------------------------------------------


def _fresh(games: list[dict]) -> dict:
    games = json.loads(json.dumps(games))   # our own copy: "used" changes during the night
    return {
        "phase": "lobby", "at": 1, "round": 0, "rounds": ROUNDS, "wave": 0,
        "teams": list(TEAM_COLORS[:TEAMS_MIN]), "captains": [], "order": [],
        "shown": 0,                   # captains tapped by hand, who are up on the TV already
        # out: sitting this round out. skip: will sit the next one out. home: gone to bed.
        "players": [],
        "challenges": [g for g in games if not g["group"]], "group_games": [g for g in games if g["group"]],
        "results": [],                # {"round", "name", "winners", "players"}: every point there is
        "crews": [], "matches": [], "earlier": [], "met": [], "judged": {}, "stood_in": {},
        "roller": None, "pick": None, "sides": [], "vetoed": False,
        "spin": None,                 # one card being drawn again: {"n", "match", "player"}
        "spot": None,                 # the match that has the whole TV: {"match", "n", "show", "secret", "seconds", ...}
        "opened": None,               # one of our games is on the TV: {"game", "id"}
        "said": None,                 # the last thing for the TV to announce: {"n", "text"}
        "awards": [], "finalists": [], "champion": None, "until": None,
    }


def current(conn: sqlite3.Connection, party_id: int) -> tuple[int, dict] | None:
    row = conn.execute("SELECT id, state FROM night WHERE party_id = ? ORDER BY id DESC LIMIT 1", (party_id,)).fetchone()
    return (row["id"], json.loads(row["state"])) if row else None


def start_new(conn: sqlite3.Connection, party_id: int, games: list[dict]) -> None:
    with transaction(conn):
        conn.execute("INSERT INTO night (party_id, state) VALUES (?, ?)", (party_id, json.dumps(_fresh(games))))
        _event(conn, party_id, None, "night_new", "A new night")


def act(conn: sqlite3.Connection, party_id: int, action: str, at: int | None = None, **args) -> dict:
    """One tap. Changes the night and saves it, or raises ActionError and changes nothing.

    args it doesn't take, or that are None, are left out."""
    found = current(conn, party_id)
    if not found:
        raise ActionError("There's no night yet.", "no_night")
    night_id, night = found
    if action == "undo":
        return _undo(conn, party_id, night_id, night)
    if action not in ACTIONS:
        raise ActionError(f"Unknown action {action}.", "bad_action")
    phases, change, label = ACTIONS[action]
    if (at is not None and at != night["at"]) or (phases and night["phase"] not in phases):
        raise ActionError("The night has moved on.", "moved_on")
    before, was = json.dumps(night), night["phase"]
    try:
        takes = inspect.signature(change).parameters
        change(night, **{k: v for k, v in args.items() if k in takes and v is not None})
    except draw.NoGame as err:
        raise ActionError(str(err), "no_game") from None
    if night["phase"] != was:
        night["at"] += 1
    after = json.dumps(night)
    with transaction(conn):
        if label:
            conn.execute("INSERT INTO night_undo (night_id, label, state) VALUES (?, ?, ?)", (night_id, label, before))
            conn.execute("DELETE FROM night_undo WHERE night_id = ? AND id NOT IN"
                         " (SELECT id FROM night_undo WHERE night_id = ? ORDER BY id DESC LIMIT ?)",
                         (night_id, night_id, UNDO_MAX))
        conn.execute("UPDATE night SET state = ? WHERE id = ?", (after, night_id))
        _event(conn, party_id, None, f"night_{action}", label or action)
    return night


def _undo(conn, party_id: int, night_id: int, night: dict) -> dict:
    row = conn.execute("SELECT id, label, state FROM night_undo WHERE night_id = ? ORDER BY id DESC LIMIT 1",
                       (night_id,)).fetchone()
    if not row:
        raise ActionError("Nothing to undo.", "nothing")
    if night["phase"] in DRAWING:
        raise ActionError("Wait for the TV to finish.", "drawing")
    back = json.loads(row["state"])
    back["at"] = night["at"] + 1                         # a new step: what the screens show now is stale
    back["spin"] = back["said"] = None
    if back["phase"] == "rest":
        back["until"] = max(back["until"], time.time() + 60)   # not straight back out of the break
    with transaction(conn):
        conn.execute("DELETE FROM night_undo WHERE id = ?", (row["id"],))
        conn.execute("UPDATE night SET state = ? WHERE id = ?", (json.dumps(back), night_id))
        _event(conn, party_id, None, "night_undo", f"Took back: {row['label']}")
    return back


# Small helpers --------------------------------------------------------------------------


def _player(night: dict, player: int) -> dict:
    if not isinstance(player, int) or not 0 <= player < len(night["players"]):
        raise ActionError("Who's that?", "no_player")
    return night["players"][player]


def _match(night: dict, match: int) -> dict:
    if not isinstance(match, int) or not 0 <= match < len(night["matches"]):
        raise ActionError("That match is gone.", "no_match")
    return night["matches"][match]


def _name(night: dict, player: int) -> str:
    return night["players"][player]["name"]


def _names(night: dict, players: list[int]) -> str:
    return " & ".join(_name(night, p) for p in players)


def here(night: dict) -> list[int]:
    """Everyone who can be drawn this round."""
    return [i for i, p in enumerate(night["players"]) if not p["out"] and not p["home"]]


def on_team(night: dict, team: int) -> list[int]:
    return [i for i, p in enumerate(night["players"]) if p["team"] == team]


def _smallest_team(night: dict) -> int:
    counts = [len(on_team(night, t)) for t in range(len(night["teams"]))]
    return counts.index(min(counts))


def is_group(number: int) -> bool:
    """Rounds alternate, starting with a group game."""
    return number % 2 == 1


def _say(night: dict, text: str) -> None:
    night["said"] = {"n": ((night["said"] or {}).get("n") or 0) + 1, "text": text}


def _spin(night: dict, match: int, player: int | None = None) -> None:
    night["spin"] = {"n": ((night["spin"] or {}).get("n") or 0) + 1, "match": match, "player": player}


def scores(night: dict) -> dict[int, int]:
    won = Counter(p for result in night["results"] for p in result["winners"])
    return {i: won[i] for i in range(len(night["players"]))}


# Before the night starts -----------------------------------------------------------------


def _player_name(name: str) -> str:
    name = clean_name(name)
    if len(name) > PLAYER_NAME_MAX:
        raise ActionError(f"Keep it to {PLAYER_NAME_MAX} letters.", "bad_name")
    return name


def _add_player(night, name=""):
    name = _player_name(name)
    if any(p["name"].casefold() == name.casefold() for p in night["players"]):
        raise ActionError(f"{name} is already here. Add a last initial?", "name_taken")
    team = None if night["phase"] in ("lobby", "captains", "draft") else _smallest_team(night)
    # Mid-round, they're in from the next one: this round is already dealt.
    dealt = night["phase"] not in ("lobby", "captains", "draft", "teams", "rest")
    night["players"].append({"name": name, "team": team, "skip": False, "out": dealt, "home": False})


def _rename_player(night, player=None, name=""):
    name = _player_name(name)
    if any(p["name"].casefold() == name.casefold() for i, p in enumerate(night["players"]) if i != player):
        raise ActionError(f"There's already a {name}.", "name_taken")
    _player(night, player)["name"] = name


def _remove_player(night, player=None):
    """Only in the lobby: later on, someone who leaves goes home and keeps their points."""
    _player(night, player)
    del night["players"][player]
    night["captains"] = [c - (c > player) for c in night["captains"] if c != player]


def _count_teams(night, count=0):
    if not isinstance(count, int) or not TEAMS_MIN <= count <= TEAMS_MAX:
        raise ActionError(f"{TEAMS_MIN} to {TEAMS_MAX} teams.", "bad_count")
    night["teams"] = list(TEAM_COLORS[:count])
    night["captains"] = night["captains"][:count]


def _captain(night, player=None):
    _player(night, player)
    if player in night["captains"]:
        night["captains"].remove(player)
    elif len(night["captains"]) < len(night["teams"]):
        night["captains"].append(player)
    else:
        raise ActionError("Every team has a captain. Tap one to take them off.", "full")


def _enough_players(night) -> None:
    need = max(PLAYERS_MIN, 2 * len(night["teams"]))
    if len(night["players"]) < need:
        raise ActionError(f"It takes at least {need} players.", "too_few")


def _draw_captains(night):
    _enough_players(night)
    chosen = night["captains"]
    others = [i for i in range(len(night["players"])) if i not in chosen]
    if len(chosen) == len(night["teams"]):
        return _start_draft(night)
    night["shown"] = len(chosen)
    night["captains"] = chosen + rng.sample(others, len(night["teams"]) - len(chosen))
    night["phase"] = "captains"


def _start_draft(night):
    for team, player in enumerate(night["captains"]):
        night["players"][player]["team"] = team
    night["order"] = rng.sample(range(len(night["teams"])), len(night["teams"]))   # the coin flip
    night["phase"] = "draft"


def undrafted(night: dict) -> list[int]:
    return [i for i, p in enumerate(night["players"]) if p["team"] is None]


def picking(night: dict) -> int:
    """Whose pick it is: down the order, then back up (A B B A A B)."""
    teams = len(night["teams"])
    turn, place = divmod(len(night["players"]) - len(undrafted(night)) - teams, teams)
    return night["order"][teams - 1 - place if turn % 2 else place]


def _draft(night, player=None):
    if _player(night, player)["team"] is not None:
        raise ActionError(f"{_name(night, player)} is taken.", "taken")
    night["players"][player]["team"] = picking(night)
    if not undrafted(night):
        night["phase"] = "teams"


def _draft_rest(night):
    while left := undrafted(night):
        night["players"][rng.choice(left)]["team"] = picking(night)
    night["phase"] = "teams"


def _name_team(night, team=None, name=""):
    if not isinstance(team, int) or not 0 <= team < len(night["teams"]):
        raise ActionError("That team is gone.", "no_team")
    name = " ".join((name or "").split())[:TEAM_NAME_MAX] or TEAM_COLORS[team]
    if name.casefold() in [t.casefold() for i, t in enumerate(night["teams"]) if i != team]:
        raise ActionError("Another team has that name.", "name_taken")
    night["teams"][team] = name


def _move_player(night, player=None, team=None):
    if not isinstance(team, int) or not 0 <= team < len(night["teams"]):
        raise ActionError("That team is gone.", "no_team")
    _player(night, player)["team"] = team


def _rounds(night, count=0):
    night["rounds"] = max(ROUNDS_MIN, night["round"], min(ROUNDS_MAX, count))


# Rounds ------------------------------------------------------------------------------------


def _next_round(night):
    night["round"] += 1
    night.update(wave=0, matches=[], earlier=[], pick=None, sides=[], spot=None, spin=None, until=None, phase="call")
    for p in night["players"]:
        p["out"], p["skip"] = p["skip"], False
    if len(here(night)) < PLAYERS_MIN:   # too few without them: nobody sits out
        for p in night["players"]:
            p["out"] = False
    awake = here(night)
    if len(awake) < draw.SMALLEST:
        raise ActionError("Everyone has gone home.", "too_few")
    order = rng.sample(awake, len(awake))
    first = 2 * -(-len(order) // 4)       # half, rounded up to an even number, so pairs work out
    if len(order) - first < draw.SMALLEST:
        first = len(order)                # too few for two waves
    night["crews"] = [] if is_group(night["round"]) else [order[:first], order[first:]]
    night["roller"] = order[0]            # in the first wave, if there are waves


def _roll(night):
    if is_group(night["round"]):
        return _draw_group(night)
    night.update(vetoed=False, spin=None)
    late = night["round"] >= night["rounds"] - LATE_ROUNDS
    night["matches"] = draw.deal(night["crews"][night["wave"]], night["challenges"], [m["game"] for m in night["earlier"]],
                                 night["met"], late, rng)
    night["phase"] = "games"


def _draw_group(night):
    left = [g for g in night["group_games"] if not g["used"]]
    if not left:
        for g in night["group_games"]:
            g["used"] = False
        left = night["group_games"]
    openers = [g for g in left if g["opener"]] if night["round"] == 1 else []
    game = rng.choice(openers or left)
    _set_group_game(night, game)
    night["phase"] = "group"


def _set_group_game(night, game: dict) -> None:
    game["used"] = True
    night["pick"] = dict(game)
    teams, count = night["teams"], len(night["teams"])
    players = {t: [p for p in on_team(night, t) if not night["players"][p]["home"]] for t in range(count)}
    if game["sides"] != 2 or count == 2:
        night["sides"] = [{"name": name, "team": t, "players": players[t]} for t, name in enumerate(teams)]
    elif count == 4:                      # two teams each side
        order = rng.sample(range(4), 4)

        def both(pair: list[int]) -> str:     # by their colors, if the names don't fit on a scoreboard
            name = " + ".join(teams[t] for t in pair)
            return name if len(name) <= TEAM_NAME_MAX else " + ".join(TEAM_COLORS[t] for t in pair)

        night["sides"] = [{"name": both(pair), "team": None,
                           "players": [p for t in pair for p in players[t]]} for pair in (order[:2], order[2:])]
    else:                                 # three teams: each one splits across the room
        halves, at = ([], []), 0
        for t in range(count):
            for p in rng.sample(players[t], len(players[t])):
                halves[at % 2].append(p)
                at += 1
        night["sides"] = [{"name": name, "team": None, "players": half}
                          for name, half in zip(("This side", "That side"), halves)]


def _choose_group(night, name=""):
    """Instead of drawing: the room already knows what it wants to play."""
    game = next((g for g in night["group_games"] if g["name"] == name), None)
    if not game:
        raise ActionError("That game isn't in the hat.", "no_game")
    _set_group_game(night, game)
    night["phase"] = "group_play"


def _drawn(night):
    """The TV finished its show, or someone tapped Skip."""
    was = night["phase"]
    if was == "captains":
        return _start_draft(night)
    if was == "names":                    # now it's known who is free to judge
        for match in night["matches"]:
            _seat_judges(night, match)
        night["met"] = sorted({*night["met"], *(pair for m in night["matches"] for pair in draw.pairs(m))})
    night["phase"] = AFTER_DRAWING[was]


def _seat_judges(night, match: dict) -> None:
    for judge in match["judges"]:
        night["judged"][str(judge)] -= 1
    draw.seat_judges(match, night["matches"], here(night), night["judged"], rng)
    for judge in match["judges"]:
        night["judged"][str(judge)] = night["judged"].get(str(judge), 0) + 1


def _swap_game(night, match: dict) -> None:
    refused = match["game"]["name"]
    others = [m["game"] for m in night["matches"] if m is not match]
    late = night["round"] >= night["rounds"] - LATE_ROUNDS
    match["game"] = dict(draw.draw_game(night["challenges"], match["kind"], others,
                                        others + [m["game"] for m in night["earlier"]], late, rng, (refused,)))
    for game in night["challenges"]:
        if game["name"] == refused and refused != match["game"]["name"]:
            game["used"] = False          # back in the hat


def _veto(night, match=None):
    if night["vetoed"]:
        raise ActionError("One veto a wave.", "vetoed")
    _swap_game(night, _match(night, match))
    night["vetoed"] = True
    _spin(night, match)


def _reroll(night, match=None):
    m = _match(night, match)
    if m["rerolled"]:
        raise ActionError("Re-rolled once already. This one stands.", "rerolled")
    _swap_game(night, m)
    m["rerolled"] = True
    _seat_judges(night, m)
    _spin(night, match)


def _stand_in(night, match=None, player=None):
    m = _match(night, match)
    if m["winner"] is not None or player not in [p for side in m["sides"] for p in side]:
        raise ActionError("They aren't playing that one.", "not_playing")
    chosen = draw.stand_in(m, night["matches"], here(night), rng)
    if chosen is None:
        raise ActionError("Nobody is free to stand in.", "nobody")
    m["sides"] = [[chosen if p == player else p for p in side] for side in m["sides"]]
    night["stood_in"][str(chosen)] = night["stood_in"].get(str(chosen), 0) + 1
    for other in night["matches"]:        # they can't judge and play at once
        if chosen in other["judges"]:
            other["votes"] = {}
            _seat_judges(night, other)
    if night["spot"] and night["spot"]["match"] == match:
        night["spot"] = None
    _spin(night, match, chosen)


def _names_up(night):
    night.update(phase="names", spin=None)


def _start_clock(night):
    night.update(phase="play", until=time.time() + CLOCK_SECONDS, spin=None)


def _win(night, match: dict, side: int) -> None:
    if not isinstance(side, int) or not 0 <= side < len(match["sides"]):
        raise ActionError("Who won?", "no_side")
    match["winner"] = side
    winners = match["sides"][side]
    night["results"].append({"round": night["round"], "name": match["game"]["name"], "winners": winners,
                             "players": draw.players_in([match])})
    _say(night, f"{_names(night, winners)} won {match['game']['name']}")
    if night["spot"] and night["matches"][night["spot"]["match"]] is match:
        night["spot"] = None


def _open_match(night, match) -> dict:
    m = _match(night, match)
    if m["winner"] is not None:
        raise ActionError("That one is settled. Undo takes it back.", "settled")
    return m


def _won(night, match=None, side=None):
    m = _open_match(night, match)
    if m["judges"]:
        raise ActionError("The judges decide that one.", "judged")
    _win(night, m, side)


def _vote(night, match=None, player=None, side=None):
    m = _open_match(night, match)
    if player not in m["judges"]:
        raise ActionError("Only its three judges vote.", "not_judge")
    if str(player) in m["votes"]:
        raise ActionError(f"{_name(night, player)} has voted.", "voted")
    if not isinstance(side, int) or not 0 <= side < len(m["sides"]):
        raise ActionError("Who won?", "no_side")
    m["votes"][str(player)] = side
    if len(m["votes"]) < len(m["judges"]):
        return
    count = Counter(m["votes"].values()).most_common()
    if len(count) > 1 and count[0][1] == count[1][1]:   # one vote each in a free-for-all: the room decides
        m["judges"], m["votes"] = [], {}
        _say(night, f"{m['game']['name']} is a tie. The room decides!")
        return
    _win(night, m, count[0][0])


def _next_wave(night):
    if night["wave"] == 0 and night["crews"][1]:
        night.update(wave=1, earlier=night["matches"], matches=[], spot=None, spin=None, until=None, opened=None,
                     phase="call", roller=rng.choice(night["crews"][1]))
    else:
        _rest(night)


def _side_won(night, side=None):
    if not isinstance(side, int) or not 0 <= side < len(night["sides"]):
        raise ActionError("Who won?", "no_side")
    winners = night["sides"][side]
    def playing(side: dict) -> list[int]:
        return [p for p in side["players"] if not night["players"][p]["out"]]

    night["results"].append({"round": night["round"], "name": night["pick"]["name"], "winners": playing(winners),
                             "players": [p for s in night["sides"] for p in playing(s)], "team": winners["team"]})
    _say(night, f"{winners['name']} won {night['pick']['name']}")
    _rest(night)


def _no_winner(night):
    """A tie, or it fell apart: no points, on with the night."""
    _rest(night)


# Our own games on the TV: the night waits while they're played (app.py opens them) ---------


def _opened(night, game="", game_id=None):
    night["opened"] = {"game": game, "id": game_id}


def _close_game(night):
    night["opened"] = None


# The spotlight: one match has the whole TV --------------------------------------------------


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


def _spotlight(night, match=None):
    m = _open_match(night, match)
    night["spot"] = {"match": match, "n": 1, **_prompt(m["game"])}


def _another(night):
    if night["spot"]:
        game = night["matches"][night["spot"]["match"]]["game"]
        night["spot"] = {"match": night["spot"]["match"], "n": night["spot"]["n"] + 1, **_prompt(game, night["spot"])}


def _timer(night):
    """Start it, or stop it. Once it has run out, start over."""
    spot = night["spot"]
    if not spot or not spot["seconds"]:
        return
    if spot["until"]:
        spot["left"], spot["until"] = max(0, round(spot["until"] - time.time())), None
        if spot["left"]:
            return
    spot["left"] = spot["left"] or spot["seconds"]
    spot["until"] = time.time() + spot["left"]


def _board(night):
    night["spot"] = None


# Breaks --------------------------------------------------------------------------------------


def _rest(night):
    night.update(phase="rest", until=time.time() + BREAK_SECONDS, spot=None, spin=None, opened=None)


def _more_time(night):
    night["until"] = max(night["until"], time.time()) + MORE_SECONDS


def _call_back(night, song=JINGLE_SECONDS):
    """Skip to the song, which lasts this long."""
    night["until"] = min(night["until"], time.time() + song)


def _rest_over(night):
    """From the TV when its countdown ends. A stale one (someone added five minutes) doesn't count."""
    if night["until"] - time.time() > 2:
        raise ActionError("Still on a break.", "too_soon")
    if night["round"] >= night["rounds"]:
        night["finalists"], night["awards"] = finalists(night), awards(night)
        night["phase"] = "awards" if night["awards"] else "finalists"
    else:
        _next_round(night)


# The final -------------------------------------------------------------------------------------


def finalists(night: dict) -> list[int]:
    """The top scorer from each team, and anyone on that team tied with them (SPEC §5.8)."""
    points, out = scores(night), []
    for team in range(len(night["teams"])):
        members = on_team(night, team)
        if members:
            best = max(points[p] for p in members)
            top = [p for p in members if points[p] == best]
            out += rng.sample(top, len(top))
    return out


def _longest(results: list[bool], wanted: bool) -> int:
    best = run = 0
    for won in results:
        run = run + 1 if won == wanted else 0
        best = max(best, run)
    return best


def awards(night: dict) -> list[dict]:
    """Handed out before the final: {"name", "why", "players", "team"}, players or a team.

    None of them says who scored most: that would give the finalists away.
    """
    out = []

    def give(name: str, why, counts: dict[int, int], least: int) -> None:
        most = max(counts.values(), default=0)
        winners = [p for p, count in counts.items() if count == most]
        if most >= least and len(winners) <= AWARD_SHARED_MOST:
            out.append({"name": name, "why": why(most), "players": winners, "team": None})

    team_wins = Counter(r["team"] for r in night["results"] if r.get("team") is not None).most_common(2)
    if team_wins and (len(team_wins) == 1 or team_wins[0][1] > team_wins[1][1]):
        team, won = team_wins[0]
        out.append({"name": "Team of the night", "why": f"{won} group game{'s' if won > 1 else ''} won",
                    "players": [], "team": team})
    won = {p: [p in r["winners"] for r in night["results"] if p in r["players"]] for p in range(len(night["players"]))}
    give("Longest dry spell", lambda n: f"{n} rounds without a win",
         {p: _longest(results, False) for p, results in won.items()}, DRY_LEAST)
    give("Longest winning streak", lambda n: f"{n} wins in a row",
         {p: _longest(results, True) for p, results in won.items()}, STREAK_LEAST)
    give("Busiest judge", lambda n: f"judged {n} matches",
         {int(p): count for p, count in night["judged"].items()}, JUDGED_LEAST)
    give("Best stand-in", lambda n: "stood in " + ("once" if n == 1 else "twice" if n == 2 else f"{n} times"),
         {int(p): count for p, count in night["stood_in"].items()}, STOOD_IN_LEAST)
    return out


def final_games(night: dict) -> list[str]:
    """Games that suit this many finalists, played or not."""
    kind = "1v1" if len(night["finalists"]) == 2 else draw.FREE_FOR_ALL
    return [g["name"] for g in night["challenges"] if kind in g["play"]]


def _final_game(night, name=""):
    game = next((g for g in night["challenges"] if g["name"] == name), None)
    if not game:
        raise ActionError("That game isn't in the hat.", "no_game")
    night["pick"], night["phase"] = dict(game), "final_play"


def _final_draw(night):
    choices = final_games(night) or [g["name"] for g in night["challenges"]]
    _final_game(night, rng.choice(choices))


def _crown(night, player=None):
    if player not in night["finalists"]:
        raise ActionError("Only a finalist can win.", "not_finalist")
    night["champion"], night["phase"] = player, "end"


# Players and games, any time -------------------------------------------------------------------


def _skip_round(night, player=None):
    p = _player(night, player)
    p["skip"] = not p["skip"]


def _go_home(night, player=None):
    p = _player(night, player)
    p["home"] = not p["home"]
    if not p["home"]:
        p["out"] = night["phase"] not in ("lobby", "teams", "rest")   # back from the next round


def _add_game(night, name="", rule="", play=None, judged=False, group=False):
    name, rule = " ".join((name or "").split())[:28], " ".join((rule or "").split())[:60]
    if not name:
        raise ActionError("What's it called?", "bad_name")
    if any(g["name"].casefold() == name.casefold() for g in night["challenges"] + night["group_games"]):
        raise ActionError(f"{name} is in the hat already.", "name_taken")
    kinds = [k for k in draw.KINDS if k in (play or [])]
    if not group and not kinds:
        raise ActionError("Pick at least one kind of match.", "no_kind")
    game = {"name": name, "rule": rule, "group": bool(group), "sides": None, "opener": False, "play": [] if group else kinds,
            "judged": bool(judged), "when": "", "opens": "", "place": "", "bag": None, "show": [], "secret": [],
            "seconds": None, "makes": "", "used": False}
    night["group_games" if group else "challenges"].append(game)


# action -> (the phases it belongs to, or None for any; what it does; its name on the Undo
# button). None: only what's on the TV changes, so Undo skips it. Anything that lasts needs
# a name, or Undo would quietly take it back along with the step before.
BEFORE = ("lobby",)
ACTIONS = {
    "add_player": (None, _add_player, "a new player"),
    "rename_player": (None, _rename_player, "a new name"),
    "remove_player": (BEFORE, _remove_player, "a player removed"),
    "count_teams": (BEFORE, _count_teams, "the number of teams"),
    "captain": (BEFORE, _captain, "a captain"),
    "captains": (BEFORE, _draw_captains, "the captains"),
    "draft": (("draft",), _draft, "a pick"),
    "draft_rest": (("draft",), _draft_rest, "the rest of the draft"),
    "name_team": (None, _name_team, "a team's name"),
    "move_player": (None, _move_player, "a move to another team"),
    "rounds": (("teams", "rest"), _rounds, "the number of rounds"),
    "start": (("teams",), _next_round, "the start"),
    "roll": (("call",), _roll, "the roll"),
    "choose_group": (("call", "group_play"), _choose_group, "the group game"),
    "drawn": (DRAWING, _drawn, None),
    "veto": (("veto",), _veto, "the veto"),
    "names": (("veto",), _names_up, "the names"),
    "reroll": (("ready",), _reroll, "the re-roll"),
    "stand_in": (("ready", "play"), _stand_in, "the stand-in"),
    "clock": (("ready",), _start_clock, "the clock"),
    "won": (("play",), _won, "a winner"),
    "vote": (("play",), _vote, "the last vote"),
    "next_wave": (("play",), _next_wave, "the end of the wave"),
    "side_won": (("group_play",), _side_won, "the winner"),
    "no_winner": (("group_play",), _no_winner, "the end of the game"),
    "opened": (("group_play", "play"), _opened, None),
    "close_game": (None, _close_game, None),
    "spotlight": (("play",), _spotlight, None),
    "another": (("play",), _another, None),
    "timer": (("play",), _timer, None),
    "board": (("play",), _board, None),
    "more_time": (("rest",), _more_time, "five more minutes"),
    "call_back": (("rest",), _call_back, "the call back"),
    "rest_over": (("rest",), _rest_over, "the end of the break"),
    "final_game": (("final_pick",), _final_game, "the final's game"),
    "final_draw": (("final_pick",), _final_draw, "the final's game"),
    "crown": (("final_play",), _crown, "the winner"),
    "skip_round": (None, _skip_round, "who sits out"),
    "go_home": (None, _go_home, "who went home"),
    "add_game": (None, _add_game, "a new game"),
}


# What the screens get -----------------------------------------------------------------------------


def scores_hidden(night: dict) -> bool:
    return night["round"] >= night["rounds"] - HIDDEN_ROUNDS and night["round"] > 0 and night["phase"] != "end"


def view(conn: sqlite3.Connection, party_id: int, has_song: bool = False) -> dict | None:
    """The night for every screen. Everyone gets the same, so nothing secret is in it: no
    votes, no answers (secret() has those), and no scores once they're hidden."""
    found = current(conn, party_id)
    if not found:
        return None
    night_id, night = found
    now, left = time.time(), lambda until: None if until is None else max(0.0, round(until - now, 1))
    undo = conn.execute("SELECT label FROM night_undo WHERE night_id = ? ORDER BY id DESC LIMIT 1", (night_id,)).fetchone()
    hidden, points = scores_hidden(night), scores(night)
    spot = night["spot"]
    keep = ("phase", "at", "round", "rounds", "wave", "teams", "captains", "crews", "roller", "sides", "vetoed",
            "spin", "shown", "opened", "said", "awards", "finalists", "champion")
    return {
        **{key: night[key] for key in keep},
        "id": night_id,
        "players": [{**p, "points": None if hidden else points[i]} for i, p in enumerate(night["players"])],
        "pick": night["pick"] and _public(night["pick"]),
        "matches": [{**{k: m[k] for k in ("kind", "sides", "judges", "winner", "rerolled")},
                     "game": _public(m["game"]), "voted": [int(j) for j in m["votes"]]} for m in night["matches"]],
        "challenges": [{k: g[k] for k in ("name", "play", "used")} for g in night["challenges"]],
        "group_games": [{k: g[k] for k in ("name", "used")} for g in night["group_games"]],
        "group_round": is_group(night["round"]) if night["round"] else None,
        "next_is_group": is_group(night["round"] + 1),
        "last_round": night["round"] >= night["rounds"],
        "picking": picking(night) if night["phase"] == "draft" else None,
        "spot": spot and {"match": spot["match"], "n": spot["n"], "show": spot["show"], "has_secret": spot["secret"] is not None,
                          "can_change": bool(spot["show"] or spot["secret"]), "seconds": spot["seconds"],
                          "going": spot["until"] is not None,
                          "left": left(spot["until"]) if spot["until"] else spot["left"]},
        "left": left(night["until"]),
        "song": SONG_SECONDS if has_song else JINGLE_SECONDS,
        "own_song": has_song,
        "scores_hidden": hidden,
        "final_games": final_games(night) if night["phase"] == "final_pick" else [],
        "undo": undo["label"] if undo and night["phase"] not in DRAWING else None,
    }


def _public(game: dict) -> dict:
    return {k: game[k] for k in ("name", "rule", "judged", "opens", "place", "bag")}


def secret(conn: sqlite3.Connection, party_id: int) -> str | None:
    """What only the tablet shows for the match in the spotlight: an answer, a word to act out."""
    found = current(conn, party_id)
    return found[1]["spot"]["secret"] if found and found[1]["spot"] else None
