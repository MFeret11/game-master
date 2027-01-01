"""Browser smoke test for Cabinet of Challenge: the slot machine on the TV, driven by the keyboard
and fake controllers.

Makes a small challenges folder with made-up games, then plays the way a party does: picks a
format, pulls the arm on each reel, uses up a reel's second pulls, waits for controllers, starts
a game, and comes back to a cabinet that has crossed it off. Also a series' card, starting
fresh, resting when it's left alone, and quitting. The console's side (batocera/gm-chain) is
played by this test. Fails on any JavaScript error.

--server-pads sends the controllers through the server's Linux input reader, as on the console
(smoke_pads.py), instead of the browser's.

Usage:  uv run python tools/smoke_cabinet.py [--server-pads] [--shots folder] [path/to/chromium]
Not part of `pytest` (it needs Chromium).
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke import Browser, Page, Server, free_port, ok, options, running, wait_for  # noqa: E402
from smoke_pads import LOOK_SECONDS, SELECT, FakeInput, pad_server  # noqa: E402
from smoke_pads import A as PAD_A, X as PAD_X  # noqa: E402

# The keys that stand for the controller's buttons. Most presses go this way: on a small computer
# a fake controller's press can last long enough for the page to repeat it.
A, B, X, Y, START, UP, DOWN, LEFT = "Enter", "Escape", "x", "y", "s", "ArrowUp", "ArrowDown", "ArrowLeft"
SETTLE = 0.7          # A does nothing for a moment after a reel stops (SETTLE_MS in the page)
SPIN_TIMEOUT = 40     # a five-second spin takes longer than that on a small computer

# category -> its games; a dict is a series (one row on the reel) and its games
GAMES = {
    "Racing": ["Kart Cup", "Drift Kings", "Boat Rush"],
    "Sports": ["Table Tennis", {"Hockey Nights": ["Hockey Nights 1", "Hockey Nights 2", "Hockey Nights 3"]}],
    "Puzzle": ["Block Drop"],
    "Minigames": ["Party Pack"],
}
HOWTO = """
Kart Cup.iso: {formats: [1v1, ffa], minutes: 4, easy: true, familiar: true, rule: "One race, not a cup", controls: "Hold A to go"}
Drift Kings.iso: {formats: [1v1]}
Boat Rush.iso: {formats: [1v1, 2v2]}
Table Tennis.iso: {formats: [1v1, 2v2]}
Hockey Nights 2.iso: {familiar: true}
Block Drop.iso: {formats: [1v1, ffa]}
Party Pack.iso: {formats: [1v1, ffa]}
"""


def make_games(folder: Path) -> Path:
    def add(where: Path, games: list) -> None:
        where.mkdir(parents=True)
        for game in games:
            if isinstance(game, dict):
                for series, its_games in game.items():
                    add(where / series, its_games)
            else:
                (where / f"{game}.iso").write_bytes(b"rom")

    for category, games in GAMES.items():
        add(folder / category, games)
    (folder / "howto.yaml").write_text(HOWTO)
    return folder


class Cabinet:
    """The TV, two controllers, and the console's part of a hand-off."""

    def __init__(self, browser: Browser, server: Server, quit_file: Path, fake: FakeInput | None, shots: Path | None):
        self.server, self.quit_file, self.fake, self.shots = server, quit_file, fake, shots
        self.tv = Page(browser, f"{server.base}/roulette", 1600, 900, mobile=False, fake_pads=not fake)
        self.tv.wait_text("Pull the arm")
        self.add_controller(0)

    def add_controller(self, i: int) -> None:
        if not self.fake:
            self.tv.js(f"window.__addPad({i})")
        elif i not in self.fake.writers:           # the server's stay on when the page starts over
            self.fake.add(i)
            time.sleep(LOOK_SECONDS)

    def shoot(self, name: str) -> None:
        if self.shots:
            time.sleep(0.5)
            (self.shots / f"cabinet-{name}.png").write_bytes(self.tv.picture())

    def press(self, *keys: str) -> None:
        for key in keys:
            self.tv.key(key)
            time.sleep(0.4)               # an up or down slides the reel for a moment

    def hold(self, button: int, down: bool) -> None:
        """A button on the first controller, held down until it's called again with False."""
        if self.fake:
            self.fake.hold(0, button, down)
        else:
            self.tv.js(f"window.__pads[0].buttons[{button}].pressed = {json.dumps(down)}")

    def in_bar(self, reel: int) -> str:
        """The name on the payline of a reel (0, 1, 2), or "" if it's blank."""
        return self.tv.js(f"document.querySelector('.rl-reel[data-reel=\"{reel}\"] .rl-row.in-bar b span')?.innerText") or ""

    def active(self) -> int:
        return int(self.tv.js("document.querySelector('.rl-reel.active')?.dataset.reel ?? -1"))

    def bring(self, name: str) -> None:
        """Look down the reel in use until this name is on the payline."""
        for _ in range(12):
            if self.in_bar(self.active()).casefold() == name.casefold():
                return
            self.press(DOWN)
        raise AssertionError(f"{name} isn't on the reel")

    def pick(self, name: str) -> None:
        self.bring(name)
        time.sleep(SETTLE)
        self.press(A)

    def pull(self) -> None:
        """Pull the arm, and hold A so the reel spins faster."""
        (self.fake or self.tv).press(0, PAD_X)
        self.hold(PAD_A, True)
        time.sleep(1.5)

    def let_go(self) -> None:
        self.hold(PAD_A, False)
        time.sleep(SETTLE)

    def reel_is(self, reel: int) -> None:
        wait_for(lambda: self.active() == reel, f"reel {reel} to be the one in use", SPIN_TIMEOUT)

    def card(self) -> str:
        """The winner card's words, once it's up."""
        wait_for(lambda: self.tv.js("!!document.querySelector('.rl-winner-card')"), "the winner card", SPIN_TIMEOUT)
        time.sleep(SETTLE)
        return self.tv.js("document.querySelector('.rl-winner-card').innerText")

    def no_errors(self) -> None:
        """Before leaving a page too: a new one starts with a clean slate."""
        assert not self.tv.errors(), f"JavaScript errors: {self.tv.errors()}"

    def games(self) -> dict:
        return json.load(urllib.request.urlopen(f"{self.server.base}/api/roulette"))

    def played(self) -> list[str]:
        return [g["name"] for c in self.games()["categories"] for g in c["games"] if g["played"]]

    def handed_off(self) -> dict:
        """What was picked, once the page has asked for it."""
        note = self.server.data / "playing.json"
        wait_for(lambda: self.quit_file.exists() and note.exists(), "the hand-off")
        assert self.quit_file.read_text() == "hand-off", "the launcher would close instead of stepping aside"
        return json.loads(note.read_text())

    def tell(self, what: str) -> None:
        """What gm-chain and launch.sh say to the server."""
        urllib.request.urlopen(urllib.request.Request(f"{self.server.base}/api/roulette/{what}", b"", method="POST"))

    def never_starts(self) -> None:
        """What they do when the game's window never came up."""
        self.quit_file.unlink()
        (self.server.data / "playing.json").unlink()
        self.tell("back?here=true")

    def play_and_come_back(self) -> None:
        """What they do around a game (batocera/)."""
        self.no_errors()
        self.quit_file.unlink()
        (self.server.data / "started").touch()
        self.tv.js("window.__before = true")
        self.tell("back?here=false")                       # the page starts over, behind the game
        wait_for(lambda: self.tv.js("!window.__before"), "the page to start over")
        self.tv.wait_text("Pull the arm")
        self.add_controller(0)
        self.tell("back?here=true")


def familiar_or_all(c: Cabinet) -> None:
    """It opens on the familiar games; Start switches to all of them, and it remembers."""
    c.tv.wait_text("Familiar games", "Start: all games")
    c.shoot("0-familiar")
    c.pick("1 v 1")
    c.reel_is(1)
    assert reel_names(c, 1) == ["Racing", "Sports"]
    c.pick("Sports")
    c.reel_is(2)
    assert reel_names(c, 2) == ["Hockey Nights"]
    c.pick("Hockey Nights")
    words = c.card().casefold()
    assert "hockey nights 2" in words and "hockey nights 1" not in words, words
    c.press(B, B, B)
    c.reel_is(0)
    c.press(START)
    c.tv.wait_text("Start: familiar games")
    c.no_errors()
    c.tv.goto(f"{c.server.base}/roulette")
    c.tv.wait_text("Pull the arm", "Start: familiar games")
    c.add_controller(0)
    ok("only familiar games until Start switches to all of them, and it remembers")


def reel_names(c: Cabinet, reel: int) -> list[str]:
    """Every name on the reel in use, looking down it once round."""
    names = []
    while (name := c.in_bar(reel).title()) not in names:
        names.append(name)
        c.press(DOWN)
    return sorted(names)


def play(cabinet: Cabinet) -> None:
    c, tv = cabinet, cabinet.tv
    assert c.active() == 0 and c.in_bar(0).casefold() == "1 v 1"
    assert tv.js("document.documentElement.scrollHeight <= innerHeight"), "the cabinet doesn't fit the TV"
    familiar_or_all(c)
    c.shoot("1-open")

    # Free-for-all: only the games that suit it, and small categories share a row.
    c.pick("Free-for-all")
    c.reel_is(1)
    c.bring("Minigames & Puzzle")
    c.press(B)
    c.reel_is(0)
    c.pick("1 v 1")
    c.reel_is(1)
    for name in ("Racing", "Sports", "Puzzle", "Minigames"):
        c.bring(name)
    c.shoot("2-categories")
    ok("the format decides what goes on the other reels")

    c.pull()
    c.reel_is(2)
    c.let_go()
    c.shoot("3-spun")
    category = c.in_bar(1).casefold()
    assert category in [name.casefold() for name in GAMES], f"the reel stopped on {category!r}"
    c.press(LEFT)                                      # back to it by hand, and choose
    c.reel_is(1)
    tv.wait_text("Pull again", "2 left")
    c.pick("Racing")
    c.reel_is(2)
    ok("a pulled reel stops on a category; going back, it says how many pulls are left")

    c.pull()
    c.card()
    c.let_go()
    tv.wait_text("Jackpot", "1 of 2 controllers on", "Waiting for controllers", "To quit")
    c.shoot("4-card")
    c.press(B)
    seen = {c.in_bar(2)}
    for left in (1, 0):                                # both second pulls: never the same game again
        c.pull()
        c.card()
        c.let_go()
        c.press(B)
        seen.add(c.in_bar(2))
        assert (f"{left} left" in tv.text().casefold()) == (left > 0), "the pulls left are wrong"
    assert len(seen) == 3, f"the reel stopped on the same game twice: {seen}"
    c.press(X)
    time.sleep(0.5)
    assert not tv.js("!!document.querySelector('.rl-winner-card')") and c.active() == 2, "a fourth pull was allowed"
    ok("three pulls stop on three different games, and there's no fourth")

    c.pick("Kart Cup")
    words = c.card()
    for part in ("Your pick", "Kart Cup", "1 v 1", "About 4 min", "Easy to pick up", "One race, not a cup", "Hold A to go"):
        assert part.casefold() in words.casefold(), f"{part!r} isn't on the card: {words!r}"
    c.press(A)
    tv.wait_text("Turn on 1 more controller")
    c.shoot("5-controllers")
    c.press(B)
    wait_for(lambda: "Turn on 1 more" not in tv.text(), "the popup to close")
    c.press(A)
    tv.wait_text("Turn on 1 more controller")
    c.add_controller(1)                        # it starts by itself once enough are on
    now = c.handed_off()
    assert (now["category"], now["game"], now["format"]) == ("Racing", "Kart Cup", "1v1"), now
    assert c.played() == [], "crossed off before the game started"
    ok("a card with too few controllers waits, then starts the game by itself")

    tv.wait_text("Starting", "Kart Cup", "To quit")
    c.shoot("5-starting")
    c.never_starts()
    tv.wait_text("Kart Cup didn't start", "Play now")
    front = "getComputedStyle(document.querySelector('%s')).zIndex"
    assert int(tv.js(front % "#toast")) > int(tv.js(front % ".rl-cab")), "the message is behind the cabinet"
    c.shoot("5-not-started")
    time.sleep(SETTLE)
    c.press(A)
    c.handed_off()
    ok("a game that doesn't start says so, and the buttons still work")

    c.play_and_come_back()
    assert c.played() == ["Kart Cup"]
    assert c.in_bar(0).casefold() == "1 v 1", "the last format isn't in the bar"
    c.pick("1 v 1")
    c.reel_is(1)
    c.bring("Racing")
    note = "getComputedStyle(document.querySelector('.rl-reel.active .rl-row.in-bar b span'), '::after').content"
    assert "just played" in tv.js(note), "nothing says why the reel won't stop there"
    c.press(A)
    c.reel_is(2)
    c.bring("Kart Cup")
    assert tv.js("document.querySelector('.rl-reel.active .rl-row.in-bar').classList.contains('out')"), "it isn't crossed off"
    c.shoot("6-crossed-off")
    ok("back from the game: it's crossed off, and its category sits a turn out")

    c.press(Y)
    c.reel_is(1)
    c.pick("Sports")
    c.reel_is(2)
    c.pick("Hockey Nights")
    words = c.card()
    assert all(f"Hockey Nights {n}".casefold() in words.casefold() for n in (1, 2, 3)), words
    c.shoot("7-series")

    def focus() -> str:
        return tv.js("document.querySelector('.rl-versions li.focus').innerText")

    first = focus()
    c.press(DOWN)
    assert focus() != first, "down didn't move to the next game of the series"
    c.press(UP)
    assert focus() == first
    c.press(X)                                         # can't agree: pick one at random
    time.sleep(4)
    chosen = focus()
    c.press(A)
    time.sleep(0.3)
    if tv.js("!!document.querySelector('.rl-pad-check')"):   # the browser's: one since the page started over
        c.hold(PAD_A, True)   # hold A: start anyway
        time.sleep(3)
        c.hold(PAD_A, False)
    assert c.handed_off()["file"].casefold() == f"{chosen}.iso".casefold()
    c.play_and_come_back()
    assert c.played() == ["Kart Cup", "Hockey Nights"]
    ok("a series: up, down, a random pick, and holding A starts it with too few controllers")

    c.hold(SELECT, True)
    tv.wait_text("Keep holding Select")
    c.shoot("8-fresh")
    c.hold(SELECT, False)
    wait_for(lambda: "Keep holding Select" not in tv.text(), "the countdown to go")
    assert len(c.played()) == 2, "letting go started fresh anyway"
    c.hold(SELECT, True)
    tv.wait_text("Fresh start", timeout=20)
    c.hold(SELECT, False)
    assert c.played() == [] and c.games()["last_category"] is None
    ok("holding Select brings every game back; letting go early doesn't")

    c.no_errors()
    tv.goto(f"{c.server.base}/roulette?idle=1")
    tv.wait_text("Pull the arm")
    c.add_controller(0)
    wait_for(lambda: tv.js("document.body.classList.contains('resting')"), "the cabinet to rest", 15)
    before = c.in_bar(0)
    c.press(DOWN)
    assert not tv.js("document.body.classList.contains('resting')") and c.in_bar(0) == before, "waking it did more than wake it"
    c.no_errors()
    tv.goto(f"{c.server.base}/roulette")
    tv.wait_text("Pull the arm")
    tv.key("ArrowDown")                                # the keyboard works too
    wait_for(lambda: c.in_bar(0) != before, "the arrow key to move the reel")
    tv.key("Escape")
    tv.wait_text("Press B again to leave")
    tv.key("Escape")
    wait_for(lambda: c.quit_file.exists() and c.quit_file.read_text() == "", "the page to quit")
    c.no_errors()
    ok("left alone it rests, any button wakes it, and B twice quits")


def main() -> int:
    server_pads = "--server-pads" in sys.argv[1:]
    shots, chromium = options([a for a in sys.argv[1:] if a != "--server-pads"])
    with tempfile.TemporaryDirectory(prefix="gm-cabinet-", ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        quit_file = tmp / "quit"
        settings = {"GM_CHALLENGES": str(make_games(tmp / "challenges")), "GM_CHAIN": "/bin/true", "GM_QUIT_FILE": str(quit_file)}
        fake = FakeInput(tmp) if server_pads else None
        server = pad_server(free_port(), tmp / "data", fake, settings) if fake else Server(free_port(), tmp / "data", settings)
        with running(server, chromium, tmp) as browser:
            play(Cabinet(browser, server, quit_file, fake, shots))
    print("\nAll good.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
