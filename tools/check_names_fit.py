"""Do team names as long as the app allows fit everywhere? Peril with two, three and six teams,
Household Quarrel, and Game Night's teams, on the TV, the judge's phone and a player's phone.

Usage:  uv run python tools/check_names_fit.py [--only peril2] [--shots folder] [path/to/chromium]
Peril needs data/clues.db, like tools/smoke_gamepad.py.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from gamemaster.team_names import NAME_MAX  # noqa: E402
from smoke import ROOT, Page, Server, free_port, options, running  # noqa: E402

# As long as it gets in words, in one word, and in between.
NAMES = [n[:NAME_MAX].strip() for n in (
    "The Magnificent Wobbling Mammoths Who Never Win Anything At Home Ever", "Wmwm" * 20,
    "Wandering Wombats With Big Dreams", "Mighty Meatball Mob", "Owls", "We Would Have Won With More Time And Much Better Snacks, Mom!!!!!")]
TV_SHAPES = ((1920, 1080), (1280, 800))
# Everything with words in it that's cut off, or off the screen. Only what's drawn, and not the takeovers' spinning rays.
CUT = """(() => { const bad = [];
  for (const el of document.querySelectorAll('body *')) {
    const own = [...el.childNodes].some((n) => n.nodeType === 3 && n.data.trim());
    const box = el.getBoundingClientRect();
    if (el.closest(SHORT)) continue;
    if (!own || !box.width || getComputedStyle(el).visibility === 'hidden') continue;
    let hidden = box.left < -2 || box.right > innerWidth + 2, scrolls = SCROLLS;
    for (let up = el; up && !hidden; up = up.parentElement) {
      const css = getComputedStyle(up);
      if (css.overflowX === 'visible' && css.overflowY === 'visible') continue;
      if (['auto', 'scroll'].includes(css.overflowY)) { scrolls = true; break; }
      const edge = up.getBoundingClientRect();
      hidden = box.right > edge.right + 2 || box.bottom > edge.bottom + 2 || (up === el && el.scrollHeight > el.clientHeight + 2);
    }
    hidden ||= !scrolls && (box.top < -2 || box.bottom > innerHeight + 2);
    if (hidden) bad.push(el.className + ': ' + el.textContent.slice(0, 30));
  }
  const under = document.querySelector('.sv-round .jp-status')?.getBoundingClientRect().top;
  for (const el of document.querySelectorAll('.sv-tile, .sv-middle > :last-child > *')) if (el.getBoundingClientRect().bottom > under + 1) bad.push('under the status line: ' + el.className);
  return bad.join(' | '); })()"""
MAY_CUT = ("jp-cat-note", "banner")      # shortened, or waiting off the screen, on purpose
SHORT = "'.host-score, .jp-name-box'"     # reminders of names that are in full elsewhere


class Check:
    def __init__(self, browser, base: str, shots: Path | None):
        self.base, self.shots, self.problems = base, shots, []
        self.tv = Page(browser, "about:blank", 1920, 1080, mobile=False)
        self.judge, self.phone = Page(browser, "about:blank", 390, 780), Page(browser, "about:blank", 390, 780)

    def act(self, game: str, action: str, **args) -> None:
        urllib.request.urlopen(urllib.request.Request(f"{self.base}/api/{game}", json.dumps({"action": action, **args}).encode(),
                                                      {"Content-Type": "application/json"}))

    def game(self, name: str) -> dict:
        return json.load(urllib.request.urlopen(f"{self.base}/api/{name}/state"))[name]

    def look(self, name: str, wait: float = 0.5, phones: bool = True) -> None:
        """Nothing on any screen is cut off now."""
        time.sleep(wait)
        for shape in TV_SHAPES if wait < 1 and phones else TV_SHAPES[:1]:
            self.tv.resize(*shape)
            time.sleep(0.1)
            self._look(self.tv, f"{name}-tv-{shape[0]}")
        self.tv.resize(*TV_SHAPES[0])
        for page, who in ((self.judge, "judge"), (self.phone, "phone")) if phones else ():
            self._look(page, f"{name}-{who}")

    def _look(self, page: Page, name: str) -> None:
        cut = " | ".join(c for c in (page.js(CUT.replace("SHORT", SHORT).replace("SCROLLS", "true" if page is self.phone else "false")) or "").split(" | ") if c and not c.startswith(MAY_CUT))
        if cut:
            self.problems.append(f"{name}: {cut[:300]}")
        if self.shots:
            (self.shots / f"{name}.png").write_bytes(page.picture())

    def open(self, page: str, buzz: str) -> None:
        self.tv.goto(f"{self.base}/{page}")
        self.judge.goto(f"{self.base}/judge")
        self.phone.goto(f"{self.base}{buzz}")
        self.tv.wait_text("Press any button")
        self.tv.key("Enter")


def peril(check: Check, count: int) -> None:
    names, act, tag = NAMES[:count], lambda *a, **k: check.act("peril", *a, **k), f"peril{count}"
    act("new", fresh_names=True)
    while len(check.game("peril")["teams"]) < count:
        act("add_team")
    for team, name in enumerate(names, start=1):
        act("rename_team", team=team, name=name)
    check.open("peril", "/buzz")
    check.look(f"{tag}-1-setup")
    act("double_troubles", on=False)
    act("start")
    act("picker", team=1)
    check.look(f"{tag}-2-board")
    act("open", clue_id=next(c["id"] for cat in check.game("peril")["categories"] for c in cat["clues"]))
    act("open_buzzers")
    check.look(f"{tag}-3-open")
    act("judge_buzz", team=1)
    check.look(f"{tag}-4-takeover", phones=False)
    check.look(f"{tag}-5-buzzed", wait=1.2)
    act("judge", right=False)
    check.look(f"{tag}-6-wrong", wait=0.8, phones=False)
    check.look(f"{tag}-7-steal", wait=1.5)
    act("judge_buzz", team=2)
    act("judge", right=True)
    check.look(f"{tag}-8-right", wait=0.8, phones=False)
    check.look(f"{tag}-9-revealed", wait=2)
    act("board")
    act("final")
    check.look(f"{tag}-10-final", wait=2.6)
    act("finish")
    check.look(f"{tag}-11-champion", wait=1, phones=False)
    check.look(f"{tag}-12-winner", wait=4)


def quarrel(check: Check) -> None:
    act = lambda *a, **k: check.act("survey", *a, **k)  # noqa: E731
    act("new", fresh_names=True)
    for team in (1, 2):
        act("rename_team", team=team, name=NAMES[team - 1])
    check.open("survey", "/buzz?game=survey")
    check.look("quarrel-1-setup")
    act("start")
    act("show_question")
    act("buzz", team=1)
    check.look("quarrel-2-buzzed", wait=1.6)
    act("reveal", rank=2)
    check.look("quarrel-3-beat-it", wait=1)
    act("strike")
    check.look("quarrel-4-choose", wait=1.8)
    act("control", team=1)
    check.look("quarrel-5-play")
    for _ in range(3):
        act("strike")
    check.look("quarrel-6-steal", wait=1.8)
    act("strike")
    check.look("quarrel-7-over", wait=2.4)
    act("finish")
    check.look("quarrel-8-winner", wait=5)


def night(check: Check) -> None:
    act = lambda *a, **k: check.act("night", *a, **k)  # noqa: E731
    check.tv.goto(f"{check.base}/tv")
    check.judge.goto(f"{check.base}/")
    for i in range(12):
        act("add_player", name=f"Wilhelmina{i:02}")
    act("plan")
    act("count_teams", count=4)
    act("captains")
    act("drawn")
    act("draft_rest")
    for team in range(4):
        act("name_team", team=team, name=NAMES[team])
    check.tv.wait_text("Teams are set")
    check.phone.goto(f"{check.base}/me")                 # a guest on the team with the longest name
    check.phone.wait_text("Who are you?")
    check.phone.tap("Wilhelmina02")
    check.phone.wait_text("You're on")
    check.look("night-1-teams")
    act("start")
    act("choose_group", name="Charades")
    check.tv.wait_text("Charades")
    check.look("night-2-group", wait=0.8)
    act("side_won", side=1)
    check.look("night-3-break", wait=4)               # once the winner's band has gone


PARTS = {"peril2": lambda check: peril(check, 2), "peril3": lambda check: peril(check, 3), "peril6": lambda check: peril(check, 6),
         "quarrel": quarrel, "night": night}


def main() -> int:
    args, parts = sys.argv[1:], list(PARTS)
    if "--only" in args:
        at = args.index("--only")
        parts = args[at + 1].split(",")
        del args[at:at + 2]
    shots, chromium = options(args)
    clues = ROOT / "data" / "clues.db"
    if not clues.exists():
        print("Needs data/clues.db (run: uv run python -m gamemaster.peril)")
        return 1
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        (Path(tmp) / "data").mkdir()
        shutil.copy(clues, Path(tmp) / "data" / "clues.db")
        server = Server(free_port(), Path(tmp) / "data")
        with running(server, chromium, Path(tmp)) as browser:
            check = Check(browser, server.base, shots)
            for part in parts:
                PARTS[part](check)
            for page in (check.tv, check.judge, check.phone):
                assert not page.errors(), page.errors()
    print("\n".join(check.problems) or f"Names of {NAME_MAX} letters fit everywhere.")
    return bool(check.problems)


if __name__ == "__main__":
    sys.exit(main())
