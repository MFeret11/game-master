"""Browser smoke test for a whole Peril game: the TV, the judge's phone and three controllers.

The controllers pick teams (one takes Purple, the judge adds Green) and buzz; one falls
asleep and wakes up. Everything else happens on the judge's phone (/judge), by tapping what it says:
setup, all 20 clues (with steals, clues nobody gets and both Double Troubles), undo,
Final Peril and Play again. The scores are checked after every clue. Then a two-team
game, and Household Quarrel with the same teams. Fails on any JavaScript error.

Two ways to fake them:
  (default)       in the browser, like a laptop with controllers plugged in.
  --server-pads   through the server's Linux input reader (gamemaster/gamepads.py),
                  the way the Batocera console works: each fake controller is a
                  pipe standing in for /dev/input/eventN, fed real kernel input
                  events (key codes and d-pad hat axes).

Usage:  uv run python tools/smoke_gamepad.py [--server-pads] [--shots folder] [path/to/chromium]
--shots saves a picture of every different screen.
Needs Chromium and the downloaded clues (data/clues.db). Not part of `pytest`.
"""

from __future__ import annotations

import json
import random
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import urllib.request  # noqa: E402

from smoke_pads import A, B, DOWN, RIGHT, START, X, FakeInput, pad_server  # noqa: E402
from smoke import ROOT, STEP_PAUSE, Browser, Page, Server, free_port, ok, options, running, wait_for  # noqa: E402


def main() -> int:
    server_pads = "--server-pads" in sys.argv[1:]
    shots, chromium = options([a for a in sys.argv[1:] if a != "--server-pads"])
    clues = ROOT / "data" / "clues.db"
    if not clues.exists():
        print("Needs data/clues.db (run: uv run python -m gamemaster.peril)")
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "data").mkdir()
        shutil.copy(clues, tmp / "data" / "clues.db")
        for extra in ("peril-approved.txt", "peril-easy.yaml"):      # the hand-picked lists, if there are any
            if (ROOT / "data" / extra).exists():
                shutil.copy(ROOT / "data" / extra, tmp / "data" / extra)
        fake = FakeInput(tmp) if server_pads else None
        server = pad_server(free_port(), tmp / "data", fake) if fake else Server(free_port(), tmp / "data")
        with running(server, chromium, tmp) as browser:
            print("Controllers: " + ("through the server's input reader (like the console)" if fake else "in the browser"))
            run(browser, server.base, fake, shots)
    print("\nAll good.")
    return 0


def phones_only(browser: Browser, base: str, fake: FakeInput | None, tv: Page, press) -> None:
    """A game where everyone buzzes from a phone, with the controllers on but not playing."""
    def survey():
        return json.load(urllib.request.urlopen(f"{base}/api/survey/card"))["card"]

    # Controllers that played earlier tonight, on a TV that has just been opened again.
    tv.goto(f"{base}/survey")
    tv.wait_text("Press any button")
    if not fake:
        for i in range(3):
            tv.js(f"window.__addPad({i})")
    press(0, A)
    judge = Page(browser, f"{base}/judge", 390, 780, mobile=True)
    judge.wait_text("Set up the game")

    # An old tab took the judge's place: any controller can free it, and it doesn't take it back.
    tv.wait_text("Judge is ready", "Press X or Y on a controller")
    press(2, X)
    tv.wait_text("Change the judge?")
    press(2, A)                       # A alone keeps this one
    tv.wait_text("Judge is ready")
    press(2, X)
    press(2, DOWN, A)
    tv.wait_text("Judge: scan this")
    judge.wait_text("You're not the judge now")
    old, judge = judge, Page(browser, f"{base}/judge", 390, 780, mobile=True)
    judge.wait_text("Set up the game")
    tv.wait_text("Judge is ready")
    assert "Set up the game" not in old.text(), "the old judge's phone still runs the game"
    ok("Change judge from a controller nobody joined with: the old phone lets go, a new one scans in")

    phones = []
    for team in (1, 2):
        phone = Page(browser, f"{base}/buzz?game=survey&team={team}", 390, 844, mobile=True)
        phone.wait_text("Wait for the face-off")
        phones.append(phone)
    judge.tap("Teams are ready")
    judge.tap("Start the game")
    judge.wait_text("Read it out loud")
    fake.remove(1) if fake else tv.js("window.__removePad(1)")     # asleep, then bumped
    time.sleep(2.5 if fake else 0.2)
    fake.add(1) if fake else tv.js("window.__addPad(1)")
    time.sleep(2.5 if fake else 0.2)
    for i in range(3):
        press(i, X)
    assert not survey()["round"]["answering"], "a controller nobody picked up buzzed"
    assert "Grab a controller" not in tv.text(), "a controller nobody picked up covered the game"
    phones[1].js("document.querySelector('.buzz-button').dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))")
    wait_for(lambda: survey()["round"]["answering"] == 2, "the second team's phone to buzz")
    phones[0].wait_text("buzzed first")
    judge.tap("More…")                # mid-game, from the judge's own phone
    judge.tap("Let someone else host")
    judge.tap("Yes")
    tv.wait_text("New judge: scan this", timeout=3)
    assert survey()["round"]["question"] not in judge.text(), "the old judge's phone still shows the question"
    old.tap("Host again")
    old.wait_text("buzzed in")
    wait_for(lambda: "scan this" not in tv.text(), "the corner code to go")
    for page in (tv, judge, old, *phones):
        assert not page.errors(), page.errors()
    ok("phones only: they buzz, and controllers from an earlier game stay out")


def run(browser: Browser, base: str, fake: FakeInput | None, shots: Path | None):
    rng = random.Random(7)
    tv = Page(browser, f"{base}/peril", 1920, 1080, mobile=False, fake_pads=not fake)
    tv.wait_text("Press any button")
    judge = Page(browser, "about:blank", 390, 780, mobile=True)   # the teams join before the judge does
    seen = set()

    def shoot(name):
        if not shots or name in seen:
            return
        seen.add(name)
        time.sleep(0.5)
        for page, where in ((judge, "phone"), (tv, "tv")):
            (shots / f"{len(seen):02d}-{name}-{where}.png").write_bytes(page.picture())

    def press(pad, *buttons):
        for b in buttons:
            (fake or tv).press(pad, b)
        time.sleep(0.15)

    def peril():
        return json.load(urllib.request.urlopen(f"{base}/api/peril/state"))["peril"]

    def cue(words):
        """The judge's phone says this now, and its main button is on screen."""
        cue = "document.querySelector('.host-cue')?.innerText"
        wait_for(lambda: words.casefold() in (judge.js(cue) or "").casefold(),
                 f"the judge's phone to say {words!r} (it says {judge.js(cue)!r})")
        bottom = judge.js("Math.max(...[...document.querySelectorAll('.host-btn')].map((b) => b.getBoundingClientRect().bottom), 0)")
        assert bottom <= 780, f"a main button is off the phone's screen ({bottom})"

    def tap(label):
        judge.tap(label)

    def clue_is(phase):
        wait_for(lambda: (peril()["clue"] or {}).get("phase") == phase, f"the clue to be {phase}")

    # Setup: controllers pick teams, the judge does the rest.
    for i in range(3):
        fake.add(i) if fake else tv.js(f"window.__addPad({i})")
    if fake:
        time.sleep(2.5)               # the server looks for new controllers every 2 seconds
    press(1, A)                       # the first press only clears the title screen
    tv.wait_text("Players: scan this", "Judge: scan this")   # phones first: controllers that are on don't cover the codes
    press(0, A)                       # not joined: only Start counts
    assert "Grab a controller" not in tv.text(), "a controller got in without pressing Start"
    if shots:
        (shots / "00-codes-tv.png").write_bytes(tv.picture())
    for i in range(3):
        press(i, START)
    tv.wait_text("Controller 3")
    wait_for(lambda: tv.js("document.querySelectorAll('.pad-codes .qr').length") == 2, "both codes on the picker")
    assert tv.js("document.getElementById('pad-lobby').scrollHeight <= innerHeight"), "the picker doesn't fit the TV"
    if shots:
        (shots / "00-before-the-judge-tv.png").write_bytes(tv.picture())
    judge.goto(f"{base}/judge")
    cue("Set up the game")
    tv.wait_text("Judge is ready", "Grab a controller")
    shoot("start")
    press(0, A)                       # Blue: each controller starts on a team of its own
    press(1, A)                       # Red
    press(2, RIGHT, A)                # Purple, one past Green
    wait_for(lambda: "Grab a controller" not in tv.text(), "the picker to close by itself")
    numbers = lambda: [t["team"] for t in peril()["teams"]]
    wait_for(lambda: numbers() == [1, 2, 4], "Blue, Red and Purple, and no empty Green")
    tap("+ Add a team")               # Green plays without a controller
    wait_for(lambda: numbers() == [1, 2, 3, 4], "Green to be added")
    tv.wait_text("Judge is ready")
    shoot("setup")
    ok("three controllers picked teams, the judge added one, the TV knows the judge is there")
    tap("↻ Swap")
    tap("Teams are ready")
    cue("Tell them how it works")
    shoot("rules")
    tap("Start the game")
    cue("Which team goes first?")
    shoot("who-first")
    tap("Purple")
    cue("Purple picks a square")
    shoot("board")

    # Red's controller falls asleep and wakes up: straight back to Red, nothing over the game.
    fake.remove(1) if fake else tv.js("window.__removePad(1)")
    time.sleep(2.5 if fake else 0.2)
    fake.add(1) if fake else tv.js("window.__addPad(1)")
    time.sleep(2.5 if fake else 0.2)
    assert "Grab a controller" not in tv.text(), "a controller waking up covered the game"

    press(2, START)                   # any controller's Start: the TV's own small menu
    tv.wait_text("Change teams")
    press(2, B)
    wait_for(lambda: "Change teams" not in tv.text(), "the menu to close")

    team_of = {1: 0, 2: 1, 4: 2}      # team -> its controller; Green (3) has none, so the judge taps for it
    score = {1: 0, 2: 0, 3: 0, 4: 0}
    names = {1: "Blue", 2: "Red", 3: "Green", 4: "Purple"}

    def buzz_in(team, early=False):
        if early:
            press(team_of[team], A)
        elif team in team_of:
            wait_for(lambda: tv.js("!document.querySelector('.fx-layer .fx')"), "the takeover to end")
            press(team_of[team], X)
        else:
            time.sleep(STEP_PAUSE)
            judge.click(f"[...document.querySelectorAll('.host-team')].find((b) => b.innerText.startsWith('{names[team]}'))")

    doubles = 0
    for n in range(20):
        cue(f"{names[peril()['next_team']]} picks a square")
        time.sleep(STEP_PAUSE)
        open_squares = judge.js("document.querySelectorAll('.host-board button:not(:disabled)').length")
        assert open_squares == 20 - n, open_squares
        square = f"document.querySelectorAll('.host-board button:not(:disabled)')[{rng.randrange(open_squares)}]"
        judge.click(square)
        wait_for(lambda: peril()["clue"], "a clue to open")
        clue = peril()["clue"]
        value = clue["value"]
        if clue["phase"] == "wager":
            doubles += 1
            team = peril()["next_team"]               # the app knows who picked it
            cue(f"Double Trouble for {names[team]}")
            if doubles == 2:                          # unless the judge says otherwise
                tap(f"Not {names[team]}")
                team = team % 4 + 1
                tap(names[team])
                cue(f"Double Trouble for {names[team]}")
            time.sleep(STEP_PAUSE)
            time.sleep(0.3)
            judge.js("document.querySelector('.host-amount button:last-child').click()")
            shoot("double-trouble")
            amount = int(judge.js("document.querySelector('.host-amount input').value"))
            tap("Lock in the bet")
            cue(f"Read it out loud, for {names[team]} only")
            tap("Start the clock")
            cue(f"Only {names[team]} answers")
            shoot("double-trouble-clue")
            right = rng.random() < 0.5
            tap("✓ Right" if right else "✗ Wrong")
            score[team] += amount if right else -amount
        else:
            cue("Read it out loud")
            question = json.load(urllib.request.urlopen(f"{base}/api/peril/card"))["card"]
            assert question["response"] is None, "the judge has the answer before the clue is read out"
            assert question["text"] in judge.text() and question["text"] not in tv.text(), "only the judge has the clue"
            assert not tv.js("!!document.querySelector('.jp-response')"), "the answer is on the TV before it's up"
            shoot("reading")
            if n == 0:
                buzz_in(1, early=True)
                assert peril()["clue"]["phase"] == "reading", "a buzz counted before the buzzers were open"
            if n == 3:                             # a dud: closed for no points
                tap("Skip this clue")
                wait_for(lambda: not peril()["clue"], "the board")
                continue
            tap("Open the buzzers")
            cue("Waiting for a buzz")
            answer = json.load(urllib.request.urlopen(f"{base}/api/peril/card"))["card"]["response"]
            wait_for(lambda: answer.casefold() in judge.text().casefold(), "the judge to see the answer")
            tv.wait_text(question["text"])
            # An impatient second tap in the same spot must not give the answer away.
            time.sleep(STEP_PAUSE)
            judge.hold("document.elementFromPoint(195, 680)", 0.05)
            time.sleep(0.2)
            assert peril()["clue"]["phase"] == "open", "a second tap did something"
            shoot("open")
            order = rng.sample([1, 2, 3, 4], 4)
            misses = rng.choice([0, 0, 0, 1, 1, 2, 4])
            for at, team in enumerate(order[:misses + 1]):
                buzz_in(team)
                cue(f"{names[team]} answers")
                shoot("answering")
                if at < misses:
                    tap("✗ Wrong")
                    score[team] -= value
                    if at < 3:
                        cue("Steal!")
                        shoot("steal")
                else:
                    tap("✓ Right")
                    score[team] += value
            if misses == 0 and n % 5 == 0:         # take it back, and mark it again
                cue("got it")
                shoot("got-it")
                tap("↶ Undo")
                cue("answers")
                tap("✓ Right")
        clue_is("revealed")
        wait_for(lambda: tv.js("!!document.querySelector('.jp-response-text')?.innerText"), "the answer on the TV")
        shoot("revealed")
        tap("Back to the board")
        wait_for(lambda: not peril()["clue"], "the board")
        got = {t["team"]: t["score"] for t in peril()["teams"]}
        assert got == score, f"after clue {n + 1}: {got}, should be {score}"
        assert not judge.errors() and not tv.errors(), (judge.errors(), tv.errors())
    assert doubles == 2
    ok(f"all 20 clues from the judge's phone, with steals and both Double Troubles; scores add up: {score}")

    cue("The board is done")
    shoot("board-done")
    tap("Final Peril")
    cue("Everyone writes a wager")
    shoot("final-category")
    tap("Wagers are in")
    cue("Everyone writes an answer")
    shoot("final-clue")
    tap("Pens down")
    for t in sorted(peril()["teams"], key=lambda t: t["score"]):
        if t["max_wager"]:
            cue(f"{names[t['team']]}: what did they wager?")
            tap("All in")
            shoot("final-wager")
            tap("✓ Right")
        else:
            cue(f"{names[t['team']]} had nothing to wager")
            tap("Next")
        score[t["team"]] += t["max_wager"]
    wait_for(lambda: peril()["status"] == "done", "the final scores")
    assert {t["team"]: t["score"] for t in peril()["teams"]} == score
    tv.wait_text("Peril champions")
    time.sleep(4.5)
    shoot("winner")
    ok("Final Peril, one team at a time, then the champion")

    # An old, finished game on the TV and no judge: the code is there to start a new one.
    assert not tv.js("!!document.querySelector('.judge-lost')"), "the judge is on: no code"
    judge.goto("about:blank")
    tv.wait_text("Judge: scan this", timeout=20)
    shoot("winner-no-judge")

    # No phone needed to clear it: Start, New game. A alone keeps the old one. As if the
    # console was just turned on: nobody has picked a team, and nothing covers the trophy.
    before = peril()["id"]
    if not fake:
        tv.js("localStorage.clear()")
        tv.goto(f"{base}/peril")
        tv.wait_text("Press any button")
        tv.wait_text("champion")      # the old game has loaded
        for i in range(3):
            tv.js(f"window.__addPad({i})")
        press(1, A)                   # the title screen
        press(1, A)
        tv.wait_text("Press Start for a new game")
        time.sleep(0.6)
        assert "Grab a controller" not in tv.text(), "the team picker covered the trophy"
    press(1, START)
    tv.wait_text("Back to the game", "New game", "Change teams")
    shoot("tv-menu")
    press(1, DOWN, A)
    tv.wait_text("These scores go away")
    shoot("tv-new-game")
    press(1, A)
    time.sleep(0.3)
    assert peril()["id"] == before and peril()["status"] == "done", "A alone threw the game away"
    press(1, START)
    press(1, DOWN, A)
    tv.wait_text("These scores go away")
    press(1, DOWN, A)
    wait_for(lambda: peril()["status"] == "setup" and peril()["id"] != before, "a new game from the controller")
    assert numbers() == [1, 2, 3, 4], "the same teams"
    press(1, A)                       # the title screen
    if not fake:
        tv.wait_text("Players: scan this")
        press(0, START, A)
        press(1, START, A)
        press(2, START, RIGHT, A)
        wait_for(lambda: "Grab a controller" not in tv.text(), "the picker to close by itself")
    tv.wait_text("Judge: scan this", "Tonight's categories")
    assert tv.js("Math.max(...[...document.querySelectorAll('.jp-name-box')].map((b) => b.getBoundingClientRect().bottom)) <= innerHeight"), "four teams don't fit under both codes"
    shoot("tv-new-setup")
    judge.goto(f"{base}/judge")
    cue("Set up the game")
    tap("More…")
    tap("Bring back the last game")
    cue("wins!")
    wait_for(lambda: peril()["id"] == before, "the old game back")
    wait_for(lambda: "scan this" not in tv.text(), "the corner code to go")
    ok("a finished game with no judge: the code is up, a controller starts a new game, the judge can take it back")

    # The judge's phone drops off mid-game: the TV offers the code again.
    tap("Play again")
    tap("New game")
    cue("Set up the game")
    tap("More…")                      # a new game by mistake: bring the last one back, then go on
    tap("Bring back the last game")
    cue("wins!")
    judge.js("fetch('/api/peril', {method: 'POST', headers: {'Content-Type': 'application/json'},"
             " body: JSON.stringify({action: 'rename_team', team: 1, name: 'Sharks'})}).then((r) => r.status)")
    judge.wait_text("Sharks")
    tap("Play again")                 # named teams: keep them, or start over?
    judge.wait_text("Same teams?", "Keep the names: Sharks, Red, Green, Purple")
    shoot("same-teams")
    tap("New team names")
    cue("Set up the game")
    assert [t["name"] for t in peril()["teams"]] == ["Blue", "Red", "Green", "Purple"]
    tap("Off")                        # this one without Double Troubles
    wait_for(lambda: not peril()["double_troubles"], "Double Troubles to be off")
    tap("Teams are ready")
    tap("Start the game")
    cue("Which team goes first?")
    tap("More…")
    tap("Fix a score")
    tap("Red")
    shoot("fix-score")
    tap("+ Give")
    wait_for(lambda: [t["score"] for t in peril()["teams"]] == [0, 100, 0, 0], "Red's score to be fixed")
    cue("Which team goes first?")
    judge.goto("about:blank")
    tv.wait_text("The judge's phone dropped off", timeout=20)
    notice = "document.querySelector('.judge-lost').getBoundingClientRect()"
    assert tv.js(f"{notice}.height") < 60, "the notice covers more than a line of the game"
    shoot("judge-dropped")
    tv.js("document.querySelector('.judge-lost').classList.add('long')")
    shoot("judge-dropped-a-minute-ago")
    judge.goto(f"{base}/judge")
    cue("Which team goes first?")
    wait_for(lambda: "dropped off" not in tv.text(), "the corner code to go")
    tap("More…")                      # enough for tonight: no Final Peril
    tap("End the game now")
    tap("End the game")
    cue("Red wins!")
    tv.wait_text("Peril champions")
    tap("↶ Undo")
    cue("goes first")
    ok("play again; the judge's phone dropped, the TV offered the code, and it picked up where it was")

    # Two teams now: Purple's controller has to pick again, and doesn't stop Blue from buzzing.
    tap("More…")
    tap("End the game now")
    tap("End the game")
    tap("Play again")
    tap("New game")
    cue("Set up the game")
    for name in ("Purple", "Green"):
        time.sleep(STEP_PAUSE)
        judge.js(f"document.querySelector('[aria-label=\"Remove {name}\"]').click()")
        wait_for(lambda: name not in [t["name"] for t in peril()["teams"]], f"{name} to go")
    judge.js("fetch('/api/peril', {method: 'POST', headers: {'Content-Type': 'application/json'},"
             " body: JSON.stringify({action: 'rename_team', team: 1, name: 'Sharks'})}).then((r) => r.status)")
    tap("Teams are ready")
    tap("Start the game")
    cue("Which team goes first?")
    assert numbers() == [1, 2]
    wait_for(lambda: not tv.js("!!document.querySelector('.title-screen')"), "the title screen to go")
    press(2, X)
    tv.wait_text("Grab a controller", "Sharks")
    assert "Purple" not in tv.text(), "a team that isn't playing was offered"
    tap("Red")
    while True:                       # an ordinary clue, not a Double Trouble
        time.sleep(STEP_PAUSE)
        judge.click("document.querySelector('.host-board button:not(:disabled)')")
        wait_for(lambda: peril()["clue"], "a clue to open")
        if peril()["clue"]["phase"] == "reading":
            break
        tap("Lock in the bet")
        tap("Start the clock")
        tap("✗ Wrong")
        tap("Back to the board")
        wait_for(lambda: not peril()["clue"], "the board")
    tap("Open the buzzers")
    press(2, RIGHT)                   # opens the picker again if it went away by itself
    tv.wait_text("Grab a controller")
    press(0, X)
    wait_for(lambda: peril()["clue"]["buzzed"] == 1, "Sharks to buzz while someone picks a team")
    press(2, A)
    wait_for(lambda: "Grab a controller" not in tv.text(), "the picker to close by itself")
    shoot("two-teams")
    ok("a controller whose team left picked again mid-game, and the others could still buzz")

    # Household Quarrel: the same controllers and names, without picking again.
    tv.goto(f"{base}/survey")
    tv.wait_text("Press any button")
    if not fake:
        for i in range(3):
            tv.js(f"window.__addPad({i})")
    cue("Set up the game")            # the TV set it up
    judge.wait_text("Sharks")
    press(0, A)                       # the title screen
    tv.wait_text("Players: scan this")
    press(0, A)
    assert "Grab a controller" not in tv.text(), "a controller got in without pressing Start"
    press(0, START)                   # straight back to Sharks; controller 2 is only charging
    press(1, START)
    tv.wait_text("Sharks", "Controller 2", "Anyone else? Press Start to join")
    assert "Controller 3" not in tv.text(), "the charging controller was counted"
    shoot("quarrel-same-teams")
    wait_for(lambda: "Grab a controller" not in tv.text(), "the picker to close")
    tap("Teams are ready")
    tap("Start the game")
    judge.wait_text("Read it out loud")
    press(1, X)
    judge.wait_text("Red buzzed in")
    wait_for(lambda: tv.js("!document.querySelector('.fx-layer .fx')"), "the takeover to end")
    press(2, X)                       # the charging controller gets bumped: nothing
    assert "Grab a controller" not in tv.text(), "a controller that never joined covered the game"
    press(2, START)                   # now someone needs it: it joins mid-game
    tv.wait_text("Grab a controller", "Controller 3")
    shoot("quarrel-late-join")
    press(2, START)                   # Start again is the menu, even without a team
    tv.wait_text("Change teams")
    press(2, B)
    press(2, A)
    wait_for(lambda: "Grab a controller" not in tv.text(), "the picker to close after the late join")
    press(2, START)                   # Change teams, and nobody answers: everyone keeps their team
    press(2, DOWN, DOWN, A)
    tv.wait_text("Press Start to join")
    time.sleep(11)                    # LATE_PICK_MS in gamepad.js
    assert "Grab a controller" not in tv.text(), "the picker stayed over the game"
    press(1, START)                   # the menu, so it's still in
    tv.wait_text("Change teams")
    press(1, B)
    press(2, START)
    tv.wait_text("Change judge")
    press(2, DOWN, A)
    tv.wait_text("These scores go away", "Keep playing")
    press(2, DOWN, A)
    judge.wait_text("Set up the game")
    judge.wait_text("Sharks")
    assert not judge.errors() and not tv.errors(), (judge.errors(), tv.errors())
    ok("Household Quarrel next: same names, Start brings a controller back to its team, a charging one stays out until it joins")
    judge.goto("about:blank")
    phones_only(browser, base, fake, tv, press)


if __name__ == "__main__":
    sys.exit(main())
