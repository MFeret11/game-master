// Cabinet of Challenge on the TV: a slot machine with three reels and one arm,
// readable from the couch. Pull the arm, play what the reels stop on.
//
// The reels, left to right, each filled once the one before it stops:
//   format     1 v 1, 2 v 2 or a four-player free-for-all. Only games that suit it go on the
//              other reels. The last one picked starts in the bar.
//   category   the format's kinds of games
//   game       that category's games
//
// The buttons, on any controller or a keyboard (buttons.js):
//   up/down      look through the reel in use; left/right move between filled reels
//   A            pick the row in the bar
//   X            pull the arm: that reel spins onto one at random (hold A: faster). The first
//                pull of a reel is free; pulling again uses one of RESPINS.
//   B            back a reel; on the first reel, twice quits. Y goes to the categories.
//   Start        on the first reel: only familiar games in the machine, or all of them (it
//                remembers). On the others, back a reel, like B.
//   Select       held: start fresh, every played game comes back
// On the winner card: A plays it now, B goes back to the reel, and with no press it plays by
// itself. On a series' card up/down picks one of its games, X picks one at random.
//
// This file is what the buttons do. The rest:
//   state.js      what the machine is doing right now
//   rules.js      which games go on which reel, and where a reel may stop
//   screen.js     the whole picture and the button help; cabinet.js draws the cabinet itself
//   reels.js      drawing and spinning the reels
//   card.js       the winner card; countdown.js starts its game by itself
//   popups.js     too few controllers, and starting fresh
//   buttons.js    controllers and the keyboard
//   rest.js       dimmed when it's left alone
//
// Playing a game asks the server, which hands off to batocera/gm-chain. This page stays open
// behind the game, starts over there, and is on the TV again the moment the game ends.

import { controllerCount, setServerPads } from "/static/shared/controllers.js";
import { Live } from "/static/shared/live.js";
import { backToShelf, followShelf, fromShelf } from "/static/shared/from_shelf.js";
import { post } from "/static/shared/post.js";
import { sounds } from "/static/shared/sounds.js";
import { toast } from "/static/shared/toast.js";
import { listen } from "/static/roulette/buttons.js";
import { pullStick } from "/static/roulette/cabinet.js";
import { preloadCard, refillCard, showPads, shuffleVersions } from "/static/roulette/card.js";
import { padsReady, showCountdown, startCountdown, stopCountdown } from "/static/roulette/countdown.js";
import { closePadCheck, drawPadCheck, freshDone, holdAnyway, holdFresh, holdingFresh, letGoOfFresh, openPadCheck,
  padCheckDone, padCheckOpen } from "/static/roulette/popups.js";
import { slideReel, spinTo, stopSlide } from "/static/roulette/reels.js";
import { restWhenIdle, wake } from "/static/roulette/rest.js";
import { anyFamiliar, categoryReel, drawRow, formatReel, gameReel, suiting } from "/static/roulette/rules.js";
import { draw, say } from "/static/roulette/screen.js";
import { activeReel, chosen, inBar, machine, versions, won } from "/static/roulette/state.js";

const RESPINS = 2;               // spins again allowed on each reel (refilled when the reel refills)
const LEVER_MS = 1300;           // the arm's swing down, rest and return
const LEVER_SPIN_AT = 0.42;      // share of it when the arm reaches bottom and the reel lets go
const WIN_MS = 800;              // the winner's moment (bulbs chase, letters light) before the card
const SETTLE_MS = 500;           // after a reel stops or the card comes up, A does nothing this long (see settle)
const QUIT_AGAIN_MS = 3000;      // B twice within this quits
const SHUTTING_DOWN_TRIES = 60;  // four a second: how long to wait for the last game to be gone
const NOT_STARTED_MS = 5000;     // how long it says so when a game didn't start
const FORMAT_KEY = "gm-roulette-format";   // localStorage: the last format picked
const ALL_GAMES_KEY = "gm-roulette-all-games";   // localStorage: "yes" once Start has switched to all games

let quitArmed = 0;               // time of the first B on the format reel
let settledAt = -Infinity;
let listed = false;              // the server has sent the games: before that there's nothing to draw

const busy = () => machine.spinning || machine.celebrating || machine.shuffling || machine.starting;

// Someone tapping A to hurry the reel may tap once too often: that must not pick from the next
// reel or start the game unseen.
function settle() {
  settledAt = performance.now();
  // Counted from when it is on the screen: drawing the cabinet can take a while.
  requestAnimationFrame(() => requestAnimationFrame(() => { settledAt = performance.now(); }));
}

// The games ------------------------------------------------------------------------------------

// Some names in the menu's list have a space before their punctuation ("Def Jam :
// Fight for NY"): shown without it. Only for showing; games are played by index.
const tidy = (game) => ({ ...game, name: (game.name || "").replace(/\s+([:;,!?])/g, "$1"), versions: (game.versions || []).map(tidy) });

// Get the list and start over on the first reel, on the last format picked.
async function loadGames() {
  try {
    const list = await (await fetch("/api/roulette", { cache: "no-store" })).json();
    machine.categories = (list.categories || []).map((c) => ({ ...c, games: c.games.map(tidy) }));
    machine.familiarOnly = anyFamiliar(machine.categories) && localStorage.getItem(ALL_GAMES_KEY) !== "yes";
    machine.canPlay = !!list.can_play;
    machine.lastCategory = list.last_category || null;
  } catch {
    machine.categories = [];
  }
  listed = true;
  machine.reels = [formatReel(localStorage.getItem(FORMAT_KEY))];
  machine.active = 0;
  machine.respins.format = RESPINS;
  machine.winner = machine.format = null;
  draw();
}

// Start, on the first reel: only familiar games, or all of them. The reels after it were filled
// from the other list, so they empty.
function switchGames() {
  if (machine.active || !anyFamiliar(machine.categories)) return backOrQuit();
  machine.familiarOnly = !machine.familiarOnly;
  localStorage.setItem(ALL_GAMES_KEY, machine.familiarOnly ? "no" : "yes");
  machine.reels = machine.reels.slice(0, 1);
  sounds.move();
  draw();
}

// The reels ------------------------------------------------------------------------------------

// X: the arm swings down and springs back, and the reel spins and slows onto a row it can stop on.
function pull() {
  const reel = activeReel();
  if (reel.pulled) {
    if (!machine.respins[reel.kind]) return;
    machine.respins[reel.kind] -= 1;
  }
  reel.pulled = true;
  machine.spinning = true;
  pullStick(LEVER_MS);
  sounds.lever();
  say("");
  setTimeout(() => {                    // the arm reaches bottom: the reel lets go
    stopSlide();
    say("Hold A to spin faster");
    const row = drawRow(reel);
    if (reel.kind === "game") preloadCard(reel.rows[row]);
    spinTo(row, () => { machine.spinning = false; land(row, true); });
  }, LEVER_MS * LEVER_SPIN_AT);
}

// A: the row in the bar, as if the reel had stopped there.
function pickRow() {
  stopSlide();
  land(inBar(), false);
}

// The reel stopped on this row (spun: it clunks into place), or A picked it. A format or category
// dings and fills the next reel, which then waits for a pick or a pull; a game wins.
function land(row, spun) {
  if (spun) sounds.reelStop();
  const reel = activeReel(), landed = reel.rows[row];
  if (reel.kind === "game") {
    reel.landed.push(row);
    return win(row, spun);
  }
  sounds.chosen(spun ? 0.08 : 0);
  if (reel.kind === "format") {
    machine.format = landed.format;
    localStorage.setItem(FORMAT_KEY, landed.format);
    fillNext(categoryReel(suiting(machine.categories, landed.format, machine.familiarOnly), machine.lastCategory));
  } else fillNext(gameReel(landed.category));
}

function fillNext(reel) {
  machine.reels = [...machine.reels.slice(0, machine.active + 1), reel];
  machine.active += 1;
  machine.respins[reel.kind] = RESPINS;
  draw();
  settle();
  document.querySelector(`.rl-reel[data-reel="${machine.active}"]`)?.classList.add("fill");
}

// A short winner's moment on the machine, then its card.
function win(row, spun) {
  const game = activeReel().rows[row];
  machine.winSpun = spun;
  machine.version = Math.floor(Math.random() * (game.versions.length || 1));
  preloadCard(game);
  sounds.jackpot();
  machine.celebrating = true;
  document.body.classList.add("celebrate");
  setTimeout(() => {
    machine.celebrating = false;
    document.body.classList.remove("celebrate");
    machine.winner = row;
    startCountdown(play);
    draw();
    settle();
  }, WIN_MS);
}

// Left/right, B and Y: another reel, if it is filled.
function switchReel(to) {
  if (!machine.reels[to] || to === machine.active) return;
  stopSlide();
  machine.active = to;
  sounds.move();
  draw();
}

// The winner card ------------------------------------------------------------------------------

function closeCard() {              // back to the reel, still on that row
  stopCountdown();
  machine.winner = null;
  sounds.back();
  draw();
}

function moveVersion(by) {
  const count = versions().length;
  if (count < 2) return;
  machine.version = (machine.version + by + count) % count;
  sounds.move();
  startCountdown(play);
  refillCard();
}

function anyVersion() {
  if (versions().length < 2) return;
  stopCountdown();
  shuffleVersions(() => { startCountdown(play); refillCard(); });
}

function playOrWait() {
  if (!machine.canPlay) return toast("Games start only from the console.");
  if (padsReady()) return play();
  stopCountdown();
  sounds.back();
  openPadCheck();
}

function backToCard() {
  closePadCheck();
  sounds.back();
  startCountdown(play);
  refillCard();
}

async function play() {
  stopCountdown();
  closePadCheck();
  if (machine.winner === null || machine.starting) return;
  machine.starting = true;
  const game = won(), one = chosen();
  draw();                             // the starting card, until the game's window covers it
  sounds.lockIn();
  try {
    if (fromShelf) await backToShelf();   // after the game, the console comes back to the shelf
    const ask = () => post("/api/roulette/play",
      { category: game.cat, game: game.index, version: one === game ? null : one.index, format: machine.format });
    let answer = await ask();
    // A quick pick, with the last game still shutting down behind the machine: it's next.
    for (let tries = 0; answer.status === 409 && tries < SHUTTING_DOWN_TRIES; tries++) {
      await new Promise((again) => setTimeout(again, 250));
      answer = await ask();
    }
    if (!answer.ok) throw new Error((await answer.json()).message);
  } catch (err) {
    notStarted(err.message || "Couldn't start it.");
  }
}

// Back to the game's card, with the buttons working again.
function notStarted(why) {
  machine.starting = false;
  toast(why, NOT_STARTED_MS);
  draw();
}

// Starting fresh, and leaving ------------------------------------------------------------------

async function startFresh() {
  try {
    const answer = await post("/api/roulette/reset");
    if (!answer.ok) throw new Error((await answer.json()).message);
    sounds.lockIn();
    toast("Fresh start: every game is back in the machine.");
  } catch (err) {
    toast(err.message || "Couldn't start fresh.");
  }
  await loadGames();
}

function letGoOfSelect(source) {
  if (!letGoOfFresh(source)) return;
  sounds.back();
  draw();
}

function backOrQuit() {
  if (machine.active) return switchReel(machine.active - 1);
  if (Date.now() - quitArmed < QUIT_AGAIN_MS) return quit();
  quitArmed = Date.now();
  sounds.back();
  draw(true);
  // Take "Press B again" away once it runs out, but only if the machine is still
  // waiting: redrawing a card would replay its entrance.
  setTimeout(() => { if (machine.winner === null && !busy()) draw(); }, QUIT_AGAIN_MS + 100);
}

async function quit() {
  if (fromShelf) return backToShelf();
  toast("Closing Game Master…", 10000);
  await post("/api/quit").catch(() => {});
}

// What a button does, by what's on the screen ----------------------------------------------------

const ON_THE_REELS = {
  up: () => slideReel(-1),
  down: () => slideReel(1),
  left: () => switchReel(machine.active - 1),
  right: () => switchReel(machine.active + 1),
  a: pickRow,
  x: pull,
  y: () => switchReel(1),
  b: backOrQuit,
  start: switchGames,
  select: (source) => { holdFresh(source); sounds.press(); draw(); },
};
const ON_THE_CARD = {
  up: () => moveVersion(-1),
  down: () => moveVersion(1),
  a: playOrWait,
  x: anyVersion,
  b: closeCard,
  y: () => { closeCard(); switchReel(1); },
};
const ON_THE_PAD_CHECK = { a: holdAnyway, b: backToCard };
const WITH_NO_GAMES = { b: quit };

function press(button, source) {
  if (wake() || busy() || holdingFresh()) return;
  if (button === "a" && performance.now() - settledAt < SETTLE_MS) return;
  const buttons = !machine.categories.length ? WITH_NO_GAMES : padCheckOpen() ? ON_THE_PAD_CHECK
    : machine.winner !== null ? ON_THE_CARD : ON_THE_REELS;
  buttons[button]?.(source);
}

// Every frame -------------------------------------------------------------------------------------

let padsShown = -1;
function frame(now) {
  if (controllerCount() !== padsShown) {       // a controller came or went
    padsShown = controllerCount();
    if (machine.winner !== null) { showPads(); showCountdown(); drawPadCheck(); }
  }
  if (freshDone()) startFresh();
  if (padCheckDone(now)) play();
  requestAnimationFrame(frame);
}

const live = new Live({
  onMessage: (msg) => {
    // Our game has the TV now: start over behind it, so the machine is ready the moment it ends.
    if (msg.type === "get_ready") location.reload();
    if (msg.type === "here") {         // back on the TV
      wake();                          // not dimmed, however long the game was
      // Still starting? Then the game never came up: this page starts over behind one that does.
      if (machine.starting) notStarted(`${chosen().name} didn't start. Try it again, or pick another.`);
    }
    if (msg.type === "state" && !machine.starting) followShelf(msg.state, "roulette", live);
    if (msg.type === "pads") setServerPads(msg.pads);
  },
});

listen(press, letGoOfSelect);
restWhenIdle(() => busy() || holdingFresh());
addEventListener("resize", () => { if (listed && !machine.spinning) draw(); });   // the console's window does, as it opens
live.start();
loadGames();
requestAnimationFrame(frame);
