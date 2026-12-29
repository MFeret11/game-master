// Cabinet of Challenge on the TV: a slot machine with three reels and one arm,
// readable from the couch. Pull the arm, play what the reels stop on.
//
// The reels, left to right, each filled once the one before it stops:
//   format     1 v 1, 2 v 2 or a four-player free-for-all. Only games that suit it
//              (howto.yaml formats) go on the other reels. The last one picked
//              starts in the bar.
//   category   the format's categories (in 2 v 2 and free-for-all, small ones share
//              a row: MERGES), each as likely as the next however many games it has.
//   game       that category's games.
// Up/down looks through the reel in use, left/right moves between filled reels,
// A picks the row in the bar, X pulls the arm and that reel spins onto one at
// random; holding A while it spins speeds it up (FAST_SPIN). The first pull of a reel is free; pulling again uses one of RESPINS.
// B goes back a reel; on the first reel, B twice quits. Y goes to the categories.
// Holding Back (Select) for FRESH_HOLD_MS starts fresh: every played game comes
// back. A countdown shows while it is held.
//
// The winner card: A plays it now, B goes back to the reel. With no press it plays
// by itself after AUTO_PLAY_S seconds. A series (Mario Kart, Halo...) is one row;
// its card lists its games: up/down picks one (a random one to start), X picks one
// at random with a short shuffle, A plays it. The card counts the controllers that
// are on: most emulators only see controllers that were awake when the game
// started, so the countdown waits until enough are (PADS_NEEDED). A with too few on
// opens a popup instead of the game: it counts the controllers as they come on and
// starts the game once they all are. B closes it; holding A for ANYWAY_HOLD_MS
// starts the game regardless.
//
// Games already played are crossed off in every format, and the reel never stops on
// them until Start fresh (players can still pick one by hand). The category reel
// never stops on a category with nothing left to play, or on the last game's
// category twice in a row (the server keeps track).
//
// Any controller drives it (no roles, unlike Peril). Controllers come from the
// browser and, on a console, from the server (gamepads.py) over the WebSocket.
// Keyboard: arrows, Enter = A, Escape/Backspace = B, X, Y, Tab = Back (hold it).
//
// Playing a game asks the server, which hands off to batocera/gm-chain and
// closes this screen; the casino opens again when the game ends (or straight
// away if it didn't start, and then the game isn't crossed off).

import { h, Live } from "/static/live.js";
import { sounds } from "/static/sounds.js";
import { cabinet, pullStick, HELP } from "/static/cabinet.js";
import { backToNight, followNight, fromNight } from "/static/from_night.js";

const AUTO_PLAY_S = 10;
const AUTO_PLAY_SERIES_S = 20;  // longer for a series, to choose which game
const SPIN_MS = 5000;
const FAST_SPIN = 3;             // holding A while a reel spins runs it this many times faster
const SHUTTING_DOWN_TRIES = 60;  // four a second: how long to wait for the last game to be gone
const RESPINS = 2;               // spins again allowed on each reel (refilled when the reel refills)
const MIN_ROWS = 24;              // names that pass the bar at least, before slowing onto the winner
const LAPS = 3;                  // ...or this many times round a short list, whichever is more
const SLOW_POWER = 1.2;          // how hard the reel brakes: speed falls with time left to this power (higher = longer crawl at the end)
const WIND_UP = 0.12;            // share of the spin spent getting up to speed: a heavy reel starts slowly
const REEL_ROWS = 5;             // names showing on the reel; the middle one is in the bar
// The reel is drawn as a drum seen from the front: each name sits this far round
// it from the next (radians), so names away from the bar sit closer together and
// look squashed, as if the strip curves away. The bar's row stays full size.
const REEL_CURVE = 0.4;   // 2.5 rows (the window's half height) is then a quarter turn: the drum fills it
const LONG_NAME = { format: 99, category: 15, game: 20 };   // characters: longer names get smaller letters to fit
const MOVE_MS = 140;             // up/down slides the reel one name
const LEVER_MS = 1300;           // the arm's swing down, rest and return
const WIN_MS = 800;               // the winner's moment (bulbs chase, letters light) before the card
const LEVER_SPIN_AT = 0.42;       // share of it when the arm reaches bottom and the reel lets go
// Blood red and black, gold lettering: it should feel like everything rides on it.
const TENSE_AT = 0.5;             // share of the spin after which the room darkens and the heart beats
const HEARTBEAT_MS = 850;
const BUTTON = { a: 0, b: 1, x: 2, y: 3, back: 8, start: 9, up: 12, down: 13, left: 14, right: 15 };
const FRESH_HOLD_MS = 5000;     // Select held this long starts fresh
const ANYWAY_HOLD_MS = 2000;    // A held this long on the controllers popup starts the game with too few on
const SETTLE_MS = 500;          // after a reel stops or the card comes up, A does nothing this long (see settledAt)
const PADS_READY_MS = 1500;     // the popup shows that everyone is on this long, then the game starts
const SHUFFLE_MS = 1400, SHUFFLE_STEP_MS = 90;   // X on a series: how long the random pick flickers
const STICK = 0.6;
const BULBS = { across: 16, down: 4 };   // marquee bulbs along each edge of a sign
// The win's screen takes the console's colors: [main, second], by Batocera system.
const CONSOLE_COLORS = {
  gamecube: ["#5b4fd6", "#2a2170"], n64: ["#2f5bd0", "#c0182e"], wii: ["#5fb4e0", "#9aa7b3"],
  ps2: ["#1f44b0", "#0b1440"], psx: ["#8a929c", "#3b4250"], xbox: ["#3fa535", "#123d10"],
  dreamcast: ["#f07018", "#5a2408"], saturn: ["#3b46a8", "#151a40"], snes: ["#7a68c0", "#9a9aa8"],
  nes: ["#c8102e", "#555555"], naomi: ["#c0207e", "#3a0a5a"], fbneo: ["#c0207e", "#3a0a5a"],
  ports: ["#3a78b8", "#16283c"], windows: ["#3a78b8", "#16283c"], neogeocd: ["#b08a20", "#1a1a1a"],
};
const PLAIN_COLORS = ["#5e2a70", "#2a1530"];   // a console we don't know
const REPEAT_FIRST_MS = 380, REPEAT_MS = 130;
// A game name longer than this is set smaller on the card, so it keeps to two or three lines.
const LONG_TITLE = 22;

const FORMATS = [
  { id: "1v1", name: "1 v 1", note: "Head to head" },
  { id: "2v2", name: "2 v 2", note: "Two teams of two" },
  { id: "ffa", name: "Free-for-all", note: "Four players, no teams" },
];
// Small categories share a row in the four-player formats, so each category on
// the reel has a fair number of games. Names are the challenges folder names.
const MERGES = {
  "2v2": [{ name: "Racing & Shooters", of: ["Racing", "Shooters"] },
          { name: "Minigames & Puzzle", of: ["Minigames", "Puzzle"] }],
  ffa: [{ name: "Racing & Shooters", of: ["Racing", "Shooters"] },
        { name: "Minigames & Puzzle", of: ["Minigames", "Puzzle"] }],
};
// The look: "cabinet" (the arcade cabinet in cabinet.js) or "classic" (the brass slot
// machine before it). ?look=classic on the page's address picks the old one for a visit.
const LOOK = new URLSearchParams(location.search).get("look") === "classic" ? "classic" : "cabinet";
const FORMAT_KEY = "gm-roulette-format";   // localStorage: the last format picked
const QUIT_TEXT = "To quit: center button + Start";   // Batocera's Hotkey + Start; gm-chain then reopens this screen
const PADS_NEEDED = { "1v1": 2, "2v2": 4, ffa: 4 };   // controllers that must be on before a game starts by itself

const $ = (id) => document.getElementById(id);

let categories = [];    // [{ name, image, games: [{ name, image, played, versions: [...] }] }]
let canPlay = false;
let lastCategory = null; // the category of the last game played: Any skips it once
let format = null;      // the FORMATS id the format reel stopped on
// The machine's reels, as far as they are filled: format, category, game. Each is
// { kind: "format" | "category" | "game", name, pool, pos, pulled }:
//   pool    its rows, in order: [{ name, image, category, game, out }] (out: can't be spun to)
//   pos     the row in the bar; fractional while the reel moves. It counts on past
//           the end of the list (cursor() wraps it), so the red and black rows keep
//           alternating even when a list has an odd number of names.
//   pulled  the arm was pulled on this reel: pulling again uses a respin
let reels = [];
let active = 0;         // the reel up/down, A and X work on
const R = () => reels[active];
let moving = null;      // up/down slide: its animation frame
let spinning = false;
let winner = null;      // index into the games reel's pool once it stops or a row is picked
let version = 0;        // the highlighted game of a series that won
let winSpun = false;    // the win came from a pull (Jackpot), not a pick
let celebrating = false; // the winner's moment: lights on the machine, the card not up yet
let countdown = null;   // { left (ms), last (time of the last tick), timer }; stands still while controllers are missing
// When a reel last stopped or the card came up. Someone tapping A to hurry the reel may
// tap once too often: that must not pick from the next reel or start the game unseen.
let settledAt = -Infinity;
function settle() {
  settledAt = performance.now();
  // Counted from when it is on the screen: drawing the cabinet can take a while.
  requestAnimationFrame(() => requestAnimationFrame(() => { settledAt = performance.now(); }));
}
let quitArmed = 0;      // time of the first B on the format reel
let starting = false;
let freshHold = null;    // Select being held to start fresh: { source, since }
let padCheck = null;     // the controllers popup is open: { heldSince (A held to start anyway), readySince (enough are on) }, times or null
let shuffling = null;    // X picked a random game of a series: its timer
let respins = { format: 0, category: 0, game: 0 };   // spins again left on each reel

// Data ---------------------------------------------------------------------------

// Some names in the menu's list have a space before their punctuation ("Def Jam :
// Fight for NY"): shown without it. Only for showing; games are played by index.
const tidyName = (name) => (name || "").replace(/\s+([:;,!?])/g, "$1");
const tidyGame = (g) => ({ ...g, name: tidyName(g.name),
  ...(g.versions ? { versions: g.versions.map((v) => ({ ...v, name: tidyName(v.name) })) } : {}) });

async function loadGames() {
  try {
    const r = await fetch("/api/roulette", { cache: "no-store" });
    const data = await r.json();
    categories = (data.categories || []).map((c) => ({ ...c, games: c.games.map(tidyGame) }));
    canPlay = !!data.can_play;
    lastCategory = data.last_category || null;
  } catch {
    categories = [];
  }
  if (categories.length && !reels.length) openMachine();
  draw();
}

// The categories and games that suit a format. Every game keeps its place in the
// full list (the server's indexes for playing it): its category as `cat`, itself
// as `index`. A series keeps only the games that suit, each with its own `index`.
// Categories in MERGES for the format become one, at the first one's place.
function suiting(id) {
  const fits = (g) => !g.formats || g.formats.includes(id);
  const cats = categories.map((c, ci) => ({
    ...c, members: [c.name],
    games: c.games.map((g, gi) => ({
      ...g, cat: ci, index: gi,
      versions: (g.versions || []).map((v, vi) => ({ ...v, index: vi })).filter(fits),
    })).filter(fits),
  })).filter((c) => c.games.length);
  for (const m of MERGES[id] || []) {
    const parts = cats.filter((c) => m.of.includes(c.name));
    if (parts.length < 2) continue;
    const merged = { name: m.name, image: null, members: parts.map((c) => c.name),
                     games: parts.flatMap((c) => c.games) };
    cats.splice(cats.indexOf(parts[0]), 1, merged);
    for (const c of parts.slice(1)) cats.splice(cats.indexOf(c), 1);
  }
  return cats;
}

const shown = () => suiting(format);

const gamesText = (n) => `${n} game${n === 1 ? "" : "s"}`;

// The machine as it opens: the format reel, on the last format picked; the
// other two reels blank until it stops.
function openMachine() {
  const last = Math.max(0, FORMATS.findIndex((f) => f.id === localStorage.getItem(FORMAT_KEY)));
  reels = [{ ...newReel("format", "Cabinet of Challenge", FORMATS.map((f, i) => ({ name: f.name, fmt: i }))), pos: last }];
  active = 0;
  winner = null;
  format = null;
  respins.format = RESPINS;
}

// The format reel stopped: its categories fill the middle reel. A category with
// more games isn't picked more often. The last game's category, and any with every
// game played, show but the reel never stops on them.
function fillCategoryReel(fi) {
  format = FORMATS[fi].id;
  localStorage.setItem(FORMAT_KEY, format);
  const all = shown().map((c, i) => ({ name: c.name, image: c.image, members: c.members, pick: i,
    done: c.games.every((g) => g.played) }));
  // Which categories the reel may stop on: those with a game left to play, but not the
  // last game's. If that leaves none, the last one again; if every game that suits
  // the format has been played, they all count again.
  const justPlayed = (c) => c.members.includes(lastCategory);
  const left = all.filter((c) => !c.done);
  let can = left.length ? left : all;
  if (can.some((c) => !justPlayed(c))) can = can.filter((c) => !justPlayed(c));
  const pool = all.map((c) => ({ ...c, done: c.done && left.length > 0, out: !can.includes(c) }));
  reels = [reels[0], newReel("category", FORMATS[fi].name, pool)];
  respins.category = RESPINS;
  active = 1;
  winner = null;
}

// The category reel stopped: every game of the category goes on the right reel; played ones are crossed off
// and the reel never stops on them. A category with all of them played can still be
// picked by hand, and then they all count again. i is the category's place among those shown.
function fillGameReel(i) {
  const cat = shown()[i];
  const all = cat.games.map((g) => ({ ...g, category: g.cat, game: g.index }));
  const fresh = all.some((g) => !g.played);
  reels[2] = newReel("game", cat.name, all.map((g) => ({ ...g, out: fresh && !!g.played })));
  respins.game = RESPINS;
  active = 2;
  winner = null;
}

// The bar starts on the first row the reel could stop on.
function newReel(kind, name, pool) {
  return { kind, name, pool, pulled: false, landed: [], pos: Math.max(0, pool.findIndex((g) => !g.out)) };
}

const cursor = () => ((Math.round(R().pos) % R().pool.length) + R().pool.length) % R().pool.length;

// The line under the title: what the reels have settled so far.
function sideText() {
  const [, cat, games] = reels;
  if (!cat) return "Pull the arm to pick the challenge";
  if (!games) return `${cat.name} \u00b7 ${cat.pool.length} kinds of game`;
  const out = games.pool.filter((g) => g.out).length, n = games.pool.length;
  return `${cat.name} \u00b7 ${games.name}: ${out ? `${gamesText(n - out)} left, ${out} played` : gamesText(n)}`;
}

const won = () => reels[2].pool[winner];
const versions = () => (winner === null ? [] : won().versions || []);


// Drawing ------------------------------------------------------------------------

function draw() {
  const main = $("main");
  main.replaceChildren();
  if (!categories.length) drawEmpty(main);
  else drawMachine(main);
}

// Start fresh is out of the way: a faint corner note, and Select must be held
// for FRESH_HOLD_MS, counting down on screen, so it can't happen by accident.
function resetQuestion() {
  return [h("p", { class: "rl-fresh-hint" }, "Hold Select 5 s to start fresh"),
    freshHold ? h("div", { class: "ask" }, h("div", { class: "ask-box" },
      h("p", { class: "ask-question" }, "Keep holding Select to start fresh"),
      h("p", { class: "rl-count rl-fresh-count" }, freshText()),
      h("p", { class: "rl-sub" }, "Every game already played comes back to the machine. Let go to cancel."))) : null]
    .filter(Boolean);
}

const freshLeft = () => Math.max(0, FRESH_HOLD_MS - (performance.now() - freshHold.since));
const freshText = () => `${Math.ceil(freshLeft() / 1000)}…`;

function startFreshHold(source) {
  if (freshHold) return;
  freshHold = { source, since: performance.now() };
  sounds.press();
  draw();
}

function stopFreshHold(source) {
  if (!freshHold || (source && freshHold.source !== source)) return;
  freshHold = null;
  sounds.back();
  draw();
}

// Each frame while Select is held: count down, then start fresh.
function tickFreshHold() {
  if (!freshHold) return;
  if (spinning || winner !== null) { freshHold = null; return; }
  if (freshLeft() <= 0) {
    freshHold = null;
    draw();
    startFresh();
    return;
  }
  const count = document.querySelector(".rl-fresh-count");
  if (count) count.textContent = freshText();
}

function drawEmpty(main) {
  main.append(h("div", { class: "rl-empty" },
    h("h1", {}, "No challenge games yet"),
    h("p", {}, "Set GM_CHALLENGES to a folder with one subfolder per kind of game.")));
  help("B Quit");
}

function drawMachine(main) {
  const played = reels[2] ? reels[2].pool.filter((g) => g.out).map((g) => g.name) : [];
  const showCard = winner !== null && !spinning;
  // A reel is decided once the reel after it is filled; the reel in use never is,
  // since its names are being looked through again.
  const decided = (k) => reels[k] && reels[k + 1] && k !== active;
  const reelBox = (k) => h("div", { class: `rl-reel${k === active ? " active" : ""}${reels[k] ? "" : " empty"}${decided(k) ? " decided" : ""}`, "data-reel": k },
    h("div", { class: "rl-reel-rows" }, reels[k] ? null : h("div", { class: "rl-row in-bar", style: "top: calc(var(--row) * 2)" },
      h("span", {}, "?"))),
    h("div", { class: "rl-bar" }), h("div", { class: "rl-arrow l" }), h("div", { class: "rl-arrow r" }));
  const screen = showCard ? winnerScreen(won()) : h("div", { class: "rl-reels" }, reelBox(0), reelBox(1), reelBox(2));
  const playedLine = played.length ? `Already played: ${played.join(" \u00b7 ")}` : "\u00a0";
  if (LOOK === "cabinet") {
    // The cabinet: the reels (or the card) in its screen.
    const cab = cabinet(h);
    // The help is printed on the cabinet's front strip: its middle, not the TV's.
    const help = document.getElementById("help");
    help.style.setProperty("--help-x", String(HELP[0]));
    help.style.setProperty("--help-w", String(HELP[2]));
    cab.querySelector(".rl-cab-screen").append(screen);
    main.append(cab, ...(winner === null && !spinning ? resetQuestion() : []));
  }
  else main.append(h("div", { class: "rl-stage" },
    h("div", { class: "rl-marquee" }, bulbs(), h("h1", { class: "rl-title small" }, "Cabinet of Challenge")),
    h("div", { class: "rl-machine" },
      screen,
      h("div", { class: "rl-lever" }, h("div", { class: "rl-lever-arm" }, h("div", { class: "rl-lever-knob" })),
        h("div", { class: "rl-lever-base" }))),
    h("p", { class: "rl-sub" }, sideText()),
    h("p", { class: "rl-played" }, playedLine)),
    ...(winner === null && !spinning ? resetQuestion() : []));
  if (showCard) keepVersionInView();
  else reels.forEach((_, k) => paintReel(k));
  const cats = reels[1] && active !== 1 ? "   Y Categories" : "";
  if (spinning) help("");
  else if (winner !== null) {
    const choose = versions().length > 1 ? "\u2191\u2193 Choose   X Random   " : "";
    help(`${choose}${canPlay ? "A Play now   " : ""}B Back to the reel${cats}`);
  }
  else if (!active && Date.now() - quitArmed < 3000) help("Press B again to leave");
  else {
    const sides = [reels[active - 1] ? "\u2190" : "", reels[active + 1] ? "\u2192" : ""].join("");
    const back = active ? "B Back a reel" : "B Quit";
    const look = `\u2191\u2193 Look   ${sides ? `${sides} Reels   ` : ""}A Pick this one`;
    if (LOOK === "cabinet" && pullHelp()) helpAroundPull(look, `${back}${cats}`);
    else help(`${look}   ${pullHelp()}   ${back}${cats}`.replace(/ {4,}/g, "   "));
  }
}

function pullHelp() {
  if (!R().pulled) return "X Pull the arm";
  return respins[R().kind] ? `X Pull again (${respins[R().kind]} left)` : "";
}

// A reel's rows around its pos, wrapping round like a real reel. Redrawn on
// every frame of a spin: only REEL_ROWS + 2 small rows.
function paintReel(which = active) {
  const rows = document.querySelector(`.rl-reel[data-reel="${which}"] .rl-reel-rows`);
  const { pool, pos: reelPos } = reels[which] || {};
  if (!rows || !pool?.length) return;
  const n = pool.length, mid = Math.floor(REEL_ROWS / 2);
  // The curve fits more names in the window than a flat strip, so draw two extra each side.
  const first = Math.floor(reelPos) - mid - 2;
  const out = [];
  for (let k = first; k <= first + REEL_ROWS + 3; k++) {
    const i = ((k % n) + n) % n, g = pool[i];
    const off = k - reelPos;   // rows from the bar: 0 is in it
    const angle = off * REEL_CURVE;   // how far round the drum it is from the bar
    if (Math.abs(angle) >= Math.PI / 2) continue;   // round the back, out of sight
    const y = Math.sin(angle) / REEL_CURVE, squash = Math.cos(angle);   // in rows
    out.push(h("div", {
      class: `rl-row${g.out ? (g.pick === undefined ? " out" : g.done ? " skip done" : " skip") : ""}${Math.abs(off) < 0.5 ? " in-bar" : ""}${g.name.length > LONG_NAME[reels[which].kind] ? " long" : ""}`,
      style: `top: calc(var(--row) * ${y + mid}); transform: scaleY(${squash}); opacity: ${0.3 + 0.7 * squash}; ${fitVars(g.name)}`,
    }, h("b", {}, h("span", {}, g.name))));   // the b carries the payline's diamonds
  }
  rows.replaceChildren(...out);
}

// The name's longest word and whole length, in characters, for the styles that
// shrink a name until its longest word fits the reel and the whole name fits two lines.
function fitVars(name) {
  return `--w: ${Math.max(...name.split(" ").map((w) => w.length))}; --n: ${name.length}`;
}

// Up/down slides the reel one name, wrapping round.
function moveReel(by) {
  const reel = R();
  cancelAnimationFrame(moving);
  const from = reel.pos, to = Math.round(reel.pos) + by, t0 = performance.now();
  sounds.move();
  const frame = (now) => {
    const p = Math.min(1, (now - t0) / MOVE_MS);
    reel.pos = from + (to - from) * (1 - (1 - p) * (1 - p));
    paintReel();
    if (p < 1) moving = requestAnimationFrame(frame);
    else { reel.pos = to; moving = null; paintReel(); }
  };
  moving = requestAnimationFrame(frame);
}

// A picks the row in the bar, as if the reel had stopped there.
function pickRow() {
  cancelAnimationFrame(moving);
  moving = null;
  R().pos = Math.round(R().pos);
  land(cursor(), false);
}

// The win shows on the machine itself, like a digital slot machine's screen:
// the reels give way to the game's card in the same window. Only the
// card's contents are ever redrawn (moveVersion), so its entrance plays once.
function winnerScreen(g) {
  return h("div", { class: "rl-screen", style: screenColors(g) },
    h("div", { class: "rl-winner-card" }, ...cardContents(g)));
}

// The screen's colors for the game showing: a series' highlighted game decides.
function screenColors(g) {
  const shown = g.versions?.length ? g.versions[version] : g;
  const [main, second] = CONSOLE_COLORS[shown.system] || PLAIN_COLORS;
  return `--screen-a: ${main}; --screen-b: ${second};`;
}

// After a series' card is refilled: its colors follow (they fade, see styles.css).
function recolorScreen() {
  document.querySelector(".rl-screen")?.setAttribute("style", screenColors(won()));
}

// Bulbs around a sign, every third one lit at a time so the light chases round.
function bulbs() {
  const { across, down } = BULBS;
  const spots = [
    ...Array.from({ length: across }, (_, i) => [(i + 0.5) / across, 0]),
    ...Array.from({ length: down }, (_, i) => [1, (i + 0.5) / down]),
    ...Array.from({ length: across }, (_, i) => [1 - (i + 0.5) / across, 1]),
    ...Array.from({ length: down }, (_, i) => [0, 1 - (i + 0.5) / down]),
  ];
  return h("div", { class: "rl-bulbs" }, ...spots.map(([x, y], i) =>
    h("span", { class: `rl-bulb b${i % 3}`, style: `left: ${x * 100}%; top: ${y * 100}%` })));
}

// The card on the machine's screen. On the left: the name, the year and console,
// and the challenge. On the right, the full height of the card: the screenshot,
// with the box cover in front of its corner. A series lists its games on the left
// instead, and its year, console and challenge go under a smaller screenshot.
// A series shows the highlighted game's art, year and console. A series with one
// game (Hockey; Power Stone in a four-player format) names that game, with no list. (howto.yaml's mode
// and steps are read and sent, but not shown: the games are easy enough to find
// your way round.) No nulls in the list: replaceChildren (moveVersion) would print them.
function cardContents(g) {
  const list = g.versions || [];
  const shown = list.length ? list[version] : g;
  const art = shown.image || g.image;
  const challenge = FORMATS.find((f) => f.id === format);
  const series = list.length > 1;
  const details = h("div", { class: "rl-card-details" },
    h("div", { class: "rl-card-meta" }, shown.year ? h("span", { class: "rl-year" }, shown.year) : null,
      consoleLine(shown)),
    challenge ? h("p", { class: "rl-challenge" }, `${challenge.name} \u00b7 ${challenge.note}`) : null,
    // How long it takes and whether a non-gamer can just pick it up (howto.yaml minutes, easy).
    factsLine(shown, g),
    // What to play, for games where it isn't obvious (howto.yaml rule): the game's own, else its series'.
    shown.rule || g.rule ? h("p", { class: "rl-rule" }, shown.rule || g.rule) : null);
  return [
    h("div", { class: `rl-card-main${series ? " series" : ""}` },
      h("div", { class: "rl-card-info" },
        h("p", { class: "rl-sub" }, winSpun ? "Jackpot" : "Your pick"),
        (() => {
          const name = list.length === 1 ? list[0].name : g.name;
          return h("h2", { class: name.length > LONG_TITLE ? "long" : "" }, ...wholeWords(name));
        })(),
        series ? h("ul", { class: "rl-versions" }, ...list.map((v, i) =>
          h("li", { class: i === version ? "focus" : "" }, v.name))) : details,
        // A series' right side is full (art, year, challenge, time, rule): its buttons go under the list.
        series ? controlsLine(shown.controls || g.controls, SYSTEM_BUTTONS[shown.system]) : ""),
      h("div", { class: "rl-art" },
        art ? h("div", { class: "rl-art-frame" },
          h("img", { class: "rl-shot", src: art, alt: "" }),
          shown.box ? h("img", { class: "rl-box", src: shown.box, alt: "" }) : null) : null,
        series ? details : null)),
    // The buttons, across the card above the footer (under a series' list): the game's own
    // line, where they trip people up (howto.yaml controls), then the console's note (SYSTEM_BUTTONS).
    series ? "" : controlsLine(shown.controls || g.controls, SYSTEM_BUTTONS[shown.system]),
    // Its own row along the bottom, so a long list can't push it off the screen.
    h("div", { class: "rl-card-foot" },
      h("p", { class: `rl-pads${padsReady() ? " ready" : ""}` }, padsText()),
      // How to quit goes here because the card is the last thing everyone sees before the game.
      canPlay ? h("p", { class: "rl-quit" }, QUIT_TEXT) : null,
      canPlay && countdown ? h("p", { class: "rl-count" }, countdownText()) : null),
  ];
}

// Consoles whose buttons don't match the pads' labels. Batocera's GameCube
// "alternative mappings" put the buttons by position, so the game's B is the pad's X.
const SYSTEM_BUTTONS = {
  gamecube: "GameCube: when it says B, press X",
};

// One line across the card, so it takes as little of its height as it can (under a series' list it wraps).
function controlsLine(game, system) {
  if (!game && !system) return "";   // not null: replaceChildren would print it
  return h("div", { class: "rl-controls" }, h("p", {}, [game, system].filter(Boolean).join("   \u00b7   ")));
}

// "About 5 min · Easy to pick up": the game's own, else its series'. None when neither is written down.
function factsLine(shown, g) {
  const minutes = shown.minutes || g.minutes;
  const easy = shown.easy || g.easy;
  if (!minutes && !easy) return null;
  return h("p", { class: "rl-facts" },
    minutes ? h("span", {}, `About ${minutes} min`) : null,
    easy ? h("span", { class: "rl-easy" }, "Easy to pick up") : null);
}

// A name as words, with any hyphenated word (a year like 20-03) kept whole, since
// the browser would break the line at its hyphen.
function wholeWords(name) {
  return name.split(/( )/).map((w) => (w.includes("-") ? h("span", { class: "whole" }, w) : w));
}

// Fetch a series' art and console logos as its card opens, so moving through
// its games doesn't flash while each picture loads for the first time.
function preloadCard(g) {
  for (const v of g.versions || []) {
    for (const src of [v.image, v.box, v.logo]) if (src) new Image().src = src;
  }
}

// The console it runs on: the Batocera theme's logo, or its name where there is none.
function consoleLine(g) {
  if (!g.console) return null;
  return h("p", { class: "rl-console" },
    g.logo ? h("img", { src: g.logo, alt: g.console }) : h("span", {}, g.console));
}

// Moving through a series' games refills the card in place: redrawing it would
// replay its slam-down animation.
function moveVersion(by) {
  const n = versions().length;
  if (n < 2) return;
  version = (version + by + n) % n;
  sounds.move();
  if (canPlay) startCountdown();
  refillCard();
}

// Redraw the card's contents in place (its colors fade to the new game's), with
// the highlighted game of a series in view: a long list scrolls to it.
function refillCard() {
  document.querySelector(".rl-winner-card")?.replaceChildren(...cardContents(won()));
  recolorScreen();
  keepVersionInView();
}

function keepVersionInView() {
  const list = document.querySelector(".rl-versions");
  const item = /** @type {HTMLElement} */ (list?.querySelector("li.focus"));
  if (item) list.scrollTop = Math.max(0, item.offsetTop + item.offsetHeight - list.clientHeight);
}

// X on a series: flicker through its games, then land on one at random, for
// when the players can't agree which to play.
function shuffleVersion() {
  const n = versions().length;
  if (n < 2) return;
  stopCountdown();
  const target = Math.floor(Math.random() * n);
  const steps = Math.max(n, Math.round(SHUFFLE_MS / SHUFFLE_STEP_MS));
  let step = 0;
  const tick = () => {
    step += 1;
    version = step >= steps ? target : (version + 1) % n;
    refillCard();
    if (step < steps) {
      sounds.move();
      shuffling = setTimeout(tick, SHUFFLE_STEP_MS + step * 4);   // slows as it goes
      return;
    }
    shuffling = null;
    sounds.lockIn();
    if (canPlay) startCountdown();
    refillCard();
  };
  shuffling = setTimeout(tick, SHUFFLE_STEP_MS);
}

function countdownText() {
  if (!padsReady()) return "Waiting for controllers";   // the line beside it says how many
  return `Starting in ${Math.max(0, Math.ceil(countdown.left / 1000))}…`;
}

// Controllers that are on now: the server's list on a console, else the browser's.
function padCount() {
  if (serverPads) return serverPads.length;
  return [...(navigator.getGamepads?.() || [])].filter(Boolean).length;
}

const padsNeeded = () => PADS_NEEDED[format] || 2;
const padsReady = () => padCount() >= padsNeeded();

function padsText() {
  const n = padCount(), need = padsNeeded();
  if (n >= need) return `\u2713 ${n} controller${n === 1 ? "" : "s"} on`;
  return `${n} of ${need} controllers on`;   // short, to share its row; the popup says how to turn one on
}

// Refill the controller line and countdown in place when a controller comes or goes.
let lastPads = -1;
function updatePads() {
  const n = padCount();
  if (n === lastPads) return;
  lastPads = n;
  const line = document.querySelector(".rl-pads");
  if (line) {
    line.textContent = padsText();
    line.classList.toggle("ready", padsReady());
  }
  const count = document.querySelector(".rl-count");
  if (count && countdown) count.textContent = countdownText();
  if (padCheck) drawPadCheck();
}

// The controllers popup ------------------------------------------------------------
// It sits over the card, on the page's body: redrawing the machine would replay the
// card's entrance.

function openPadCheck() {
  stopCountdown();
  padCheck = { heldSince: null, readySince: null };
  sounds.back();
  drawPadCheck();
}

function closePadCheck() {
  padCheck = null;
  document.querySelector(".rl-pad-check")?.remove();
}

function drawPadCheck() {
  document.querySelector(".rl-pad-check")?.remove();
  const on = padCount(), need = padsNeeded(), missing = need - on;
  const challenge = FORMATS.find((f) => f.id === format);
  document.body.append(h("div", { class: "ask rl-pad-check" }, h("div", { class: "ask-box" },
    h("p", { class: "ask-question" }, missing > 0
      ? `Turn on ${missing} more controller${missing === 1 ? "" : "s"}` : "All controllers are on"),
    h("div", { class: "rl-pad-lights" }, ...Array.from({ length: need }, (_, i) =>
      h("span", { class: i < on ? "on" : "" }, String(i + 1)))),
    h("p", { class: "rl-sub" }, missing > 0
      ? `${challenge.name} needs ${need}, and ${on === 1 ? "1 is" : `${on} are`} on. Press the center button on each one that's off.`
      : "Starting the game…"),
    h("p", { class: "rl-pad-keys" }, missing > 0
      ? [h("span", { class: "rl-pad-anyway" }, "Hold A to start anyway"), h("span", {}, "B Go back")]
      : h("span", {}, "B Go back")))));
}

// Each frame while the popup is open: start the game once enough controllers have
// been on for a moment, or once A has been held long enough.
function tickPadCheck(now) {
  if (!padCheck) return;
  if (padsReady()) padCheck.readySince ??= now;
  else padCheck.readySince = null;
  if (!aHeld()) padCheck.heldSince = null;
  const { heldSince, readySince } = padCheck;
  /** @type {HTMLElement} */ (document.querySelector(".rl-pad-anyway"))?.style
    .setProperty("--held", String(heldSince === null ? 0 : Math.min(1, (now - heldSince) / ANYWAY_HOLD_MS)));
  if ((readySince !== null && now - readySince >= PADS_READY_MS)
    || (heldSince !== null && now - heldSince >= ANYWAY_HOLD_MS)) play();
}

function help(text) {
  $("help").textContent = text;
}

// While a reel waits for a pull, the pull is the big lit middle of the cabinet's
// front strip, and the other buttons go small on either side of it.
function helpAroundPull(before, after) {
  $("help").replaceChildren(h("span", { class: "rl-help-side" }, before),
    h("span", { class: "rl-help-pull" }, h("b", {}, "X"), R().pulled ? "Pull again" : "Pull the arm",
      R().pulled ? h("small", {}, `${respins[R().kind]} left`) : null),
    h("span", { class: "rl-help-side" }, after));
}

let toastTimer = null;
function toast(text, ms = 2500) {
  const t = $("toast");
  t.textContent = text;
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), ms);
}

// The machine ----------------------------------------------------------------------

// X pulls the arm: it swings down and springs back, and the reel spins and
// slows onto a row it can stop on. The first pull on a reel is free; after
// that each one uses a respin.
function pull() {
  if (spinning || starting) return;
  const reel = R();
  if (reel.pulled) {
    if (!respins[reel.kind]) return;
    respins[reel.kind] -= 1;
  }
  reel.pulled = true;
  if (LOOK === "cabinet") pullStick(LEVER_MS);   // the joystick on its wheel is the arm
  else {
    const lever = /** @type {HTMLElement} */ (document.querySelector(".rl-lever"));
    lever?.classList.remove("pull");
    void lever?.offsetWidth;   // restart the animation
    lever?.classList.add("pull");
  }
  sounds.lever();
  spinning = true;
  help("");
  setTimeout(spin, LEVER_MS * LEVER_SPIN_AT);   // the arm reaches bottom: the reel lets go
}

function spin() {
  stopCountdown();
  cancelAnimationFrame(moving);
  moving = null;
  const reel = R(), pool = reel.pool, n = pool.length;
  let can = pool.map((g, i) => (g.out ? -1 : i)).filter((i) => i >= 0);
  // Pulling again on the games reel never stops on a game it already stopped
  // on this round, while there is another to stop on.
  const unseen = can.filter((i) => !reel.landed.includes(i));
  if (reel.kind === "game" && unseen.length) can = unseen;
  const target = can[Math.floor(Math.random() * can.length)];
  const from = reel.pos;
  // Always down the reel, past at least MIN_ROWS names (or LAPS times round).
  let to = Math.floor(from) + Math.max(MIN_ROWS, LAPS * n);
  to += (((target - to) % n) + n) % n;
  spinning = true;
  winner = null;
  help("Hold A to spin faster");   // not draw(): that would cut the arm's swing short
  sounds.rumble();
  let nextBeat = 0;
  // The spin's own clock: it runs FAST_SPIN times faster while A is held.
  let elapsed = 0, last = performance.now();
  let lastRow = Math.round(from);
  const frame = (now) => {
    elapsed += (now - last) * (aHeld() ? FAST_SPIN : 1);
    last = now;
    const p = Math.min(1, elapsed / SPIN_MS);
    reel.pos = from + (to - from) * heavyEase(p);
    paintReel();
    const cur = Math.round(reel.pos);
    if (cur !== lastRow) {
      lastRow = cur;
      sounds.clack();
    }
    if (p >= TENSE_AT) {
      document.body.classList.add("tense");
      if (now >= nextBeat) {
        sounds.heartbeat();
        nextBeat = now + HEARTBEAT_MS;
      }
    }
    if (p < 1) return requestAnimationFrame(frame);
    reel.pos = to;
    spinning = false;
    document.body.classList.remove("tense");
    land(target, true);
  };
  requestAnimationFrame(frame);
}

// The reel stopped on row i (spun: it clunks into place), or A picked it.
// A format or category dings and fills the next reel, which then waits for a
// pick or a pull; a game plays the win's bells instead.
function land(i, spun) {
  if (spun) sounds.reelStop();
  const kind = R().kind;
  if (kind !== "game") {
    sounds.chosen(spun ? 0.08 : 0);
    if (kind === "format") fillCategoryReel(R().pool[i].fmt);
    else fillGameReel(R().pool[i].pick);
    draw();
    settle();
    document.querySelector(`.rl-reel[data-reel="${active}"]`)?.classList.add("fill");
    return;
  }
  R().landed.push(i);
  winSpun = spun;
  version = Math.floor(Math.random() * ((R().pool[i].versions?.length) || 1));
  preloadCard(R().pool[i]);
  sounds.jackpot();
  // A short winner's moment on the machine before the card comes up.
  celebrating = true;
  document.body.classList.add("celebrate");
  setTimeout(() => {
    celebrating = false;
    document.body.classList.remove("celebrate");
    winner = i;
    if (canPlay) startCountdown();
    draw();
    settle();
  }, WIN_MS);
}

// Left/right, B and Y: another reel, if it is filled.
function switchReel(to) {
  if (!reels[to] || to === active) return;
  cancelAnimationFrame(moving);
  moving = null;
  R().pos = Math.round(R().pos);
  active = to;
  sounds.move();
  draw();
}

// A heavy reel: speed builds over WIND_UP, then fades away (speed falls with
// the time left to the power SLOW_POWER), so it creeps the last few names.
// Returns how far along the spin is, 0..1, for p = share of SPIN_MS gone.
function heavyEase(p) {
  const r = WIND_UP;
  const s = SLOW_POWER + 1;
  const top = 1 / (r / 2 + (1 - r) / s);   // top speed that makes the whole spin cover 1
  if (p < r) return (top * p * p) / (2 * r);
  const q = (p - r) / (1 - r);              // 0..1 through the slowing part
  return top * (r / 2 + ((1 - r) * (1 - Math.pow(1 - q, s))) / s);
}

function startCountdown() {
  stopCountdown();
  const g = won();
  const seconds = g?.versions?.length > 1 ? AUTO_PLAY_SERIES_S : AUTO_PLAY_S;
  countdown = { left: seconds * 1000, last: Date.now(), timer: null };
  // Only the number changes: redrawing the whole card would replay its pop-in
  // animation on every tick and make it flash. The clock stands still while
  // controllers are missing.
  countdown.timer = setInterval(() => {
    const now = Date.now();
    if (padsReady()) countdown.left -= now - countdown.last;
    countdown.last = now;
    if (countdown.left <= 0) return play();
    const count = document.querySelector(".rl-count");
    if (count) count.textContent = countdownText();
  }, 250);
}

function stopCountdown() {
  if (countdown) clearInterval(countdown.timer);
  countdown = null;
}

async function play() {
  stopCountdown();
  closePadCheck();
  if (winner === null || starting) return;
  if (!canPlay) return toast("Games start only from the console.");
  starting = true;
  const g = won();
  const v = g.versions?.length ? g.versions[version].index : null;
  help("");
  toast(`Starting ${v === null ? g.name : g.versions[version].name}…`, 20000);
  sounds.lockIn();
  try {
    if (fromNight) await backToNight();   // after the game, the console comes back to the night's board
    const ask = () => fetch("/api/roulette/play", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ category: g.category, game: g.game, version: v, format }),
    });
    let r = await ask();
    // A quick pick, with the last game still shutting down behind the machine: it's next.
    for (let tries = 0; r.status === 409 && tries < SHUTTING_DOWN_TRIES; tries++) {
      await new Promise((again) => setTimeout(again, 250));
      r = await ask();
    }
    if (!r.ok) throw new Error((await r.json()).message || "Couldn't start it.");
  } catch (e) {
    starting = false;
    toast(e.message || "Couldn't start it.");
    draw();
  }
}

// Resting ------------------------------------------------------------------------
// Left alone for a while (a party can leave it up for hours), the room dims and
// the machine drifts a few pixels now and then, so nothing bright sits on the
// same spot of the TV. Any button wakes it, and that press does nothing else.
// ?idle=<seconds> sets a shorter wait, for trying it out.

const IDLE_MS = (Number(new URLSearchParams(location.search).get("idle")) || 10 * 60) * 1000;
const IDLE_CHECK_MS = 5000;    // how often to see whether it's been left alone long enough
const DRIFT_MS = 60 * 1000;    // how often the resting machine moves
const DRIFT_PX = 14;           // how far it may move: either way across, but only down,
                               // since the cabinet runs off the bottom of the TV
let lastInput = Date.now();
let drift = null;              // while resting: the timer that moves the machine

const resting = () => document.body.classList.contains("resting");

function rest() {
  document.body.classList.add("resting");
  const move = () => {
    const px = (from, to) => `${Math.round(from + Math.random() * (to - from))}px`;
    document.body.style.setProperty("--drift-x", px(-DRIFT_PX, DRIFT_PX));
    document.body.style.setProperty("--drift-y", px(0, DRIFT_PX));
  };
  move();
  drift = setInterval(move, DRIFT_MS);
}

// A button was pressed: true if it only woke the machine.
function wake() {
  lastInput = Date.now();
  if (!resting()) return false;
  clearInterval(drift);
  drift = null;
  document.body.classList.remove("resting");
  document.body.style.removeProperty("--drift-x");
  document.body.style.removeProperty("--drift-y");
  return true;
}

setInterval(() => {
  const busy = spinning || starting || shuffling || freshHold || celebrating;
  if (busy) lastInput = Date.now();
  else if (!resting() && Date.now() - lastInput >= IDLE_MS) rest();
}, IDLE_CHECK_MS);

// Input --------------------------------------------------------------------------

function act(button, source = "keys") {
  if (wake()) return;
  if (starting || celebrating) return;
  if (freshHold) return;   // nothing else while Select is held for a fresh start
  if (!categories.length) {
    if (button === "b") quit();
    return;
  }
  if (spinning) return;
  if (shuffling) return;
  if (button === "a" && performance.now() - settledAt < SETTLE_MS) return;
  if (padCheck) {   // the controllers popup, over the winner card
    if (button === "a") padCheck.heldSince = performance.now();
    if (button === "b") {
      closePadCheck();
      sounds.back();
      startCountdown();
      refillCard();
    }
    return;
  }
  if (winner !== null) {   // the winner card
    if (button === "x") return shuffleVersion();
    if (button === "up" || button === "down") return moveVersion(button === "up" ? -1 : 1);
    if (button === "a") {
      if (!canPlay) return toast("Games start only from the console.");
      return padsReady() ? play() : openPadCheck();
    }
    if (button === "b") return closeCard();
    if (button === "y") { closeCard(); return switchReel(1); }
    return;
  }
  if (button === "up" || button === "down") return moveReel(button === "up" ? -1 : 1);
  if (button === "left" || button === "right") return switchReel(active + (button === "left" ? -1 : 1));
  if (button === "a") return pickRow();
  if (button === "x") return pull();
  if (button === "y") return switchReel(1);
  if (button === "back") return startFreshHold(source);
  if (button === "b" || button === "start") {
    if (active) return switchReel(active - 1);
    if (Date.now() - quitArmed < 3000) return quit();
    quitArmed = Date.now();
    sounds.back();
    draw();
    // Take "Press B again" away once it runs out, but only if the machine is still
    // waiting: redrawing a card would replay its entrance, and a spin would lose its arm swing.
    setTimeout(() => { if (winner === null && !spinning && !starting) draw(); }, 3100);
  }
}

// B on the winner card: back to the reel, still on that row.
function closeCard() {
  stopCountdown();
  winner = null;
  sounds.back();
  draw();
}

async function startFresh() {
  try {
    const r = await fetch("/api/roulette/reset", { method: "POST" });
    if (!r.ok) throw new Error((await r.json()).message);
    sounds.lockIn();
    toast("Fresh start: every game is back in the machine.");
  } catch (e) {
    toast(e.message || "Couldn't start fresh.");
  }
  reels = [];
  await loadGames();
}

async function quit() {
  if (fromNight) return backToNight();
  toast("Closing Game Master…", 10000);
  await fetch("/api/quit", { method: "POST" }).catch(() => {});
}

// Keyboard
document.addEventListener("keydown", (e) => {
  const button = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down",
    Enter: "a", " ": "a", Escape: "b", Backspace: "b", Tab: "back", x: "x", y: "y" }[e.key];
  if (!button) return;
  e.preventDefault();
  if (button === "a") keyA = true;
  if (!e.repeat) act(button);
});
document.addEventListener("keyup", (e) => {
  if (e.key === "Tab") stopFreshHold("keys");
  if (e.key === "Enter" || e.key === " ") keyA = false;
});

// Controllers: the same press arriving from the browser and the server counts once,
// because only one source is used once the server sends any controller list.
const held = new Map();   // source id -> { buttons: Set, repeatAt, dir }
let serverPads = null;
let keyA = false;         // Enter or Space held down on the keyboard

// A held down on any controller (or the keyboard): a spinning reel speeds up.
const aHeld = () => keyA || [...held.values()].some((p) => p.buttons.has(BUTTON.a));

/** @param {number[]} pressed  @param {readonly number[]} axes */
function buttonsOf(pressed, axes = []) {
  const set = new Set(pressed);
  if (axes[0] < -STICK) set.add(BUTTON.left);
  if (axes[0] > STICK) set.add(BUTTON.right);
  if (axes[1] < -STICK) set.add(BUTTON.up);
  if (axes[1] > STICK) set.add(BUTTON.down);
  return set;
}

const NAMES = { [BUTTON.a]: "a", [BUTTON.b]: "b", [BUTTON.x]: "x", [BUTTON.y]: "y",
  [BUTTON.back]: "back", [BUTTON.start]: "start",
  [BUTTON.up]: "up", [BUTTON.down]: "down", [BUTTON.left]: "left", [BUTTON.right]: "right" };
const DIRS = [BUTTON.up, BUTTON.down, BUTTON.left, BUTTON.right];

function update(id, now, current) {
  const pad = held.get(id) || { buttons: new Set(), repeatAt: 0 };
  for (const b of current) {
    if (!pad.buttons.has(b) && NAMES[b]) {
      act(NAMES[b], id);
      if (DIRS.includes(b)) pad.repeatAt = now + REPEAT_FIRST_MS;
    }
  }
  const dir = DIRS.find((b) => current.has(b));
  if (dir !== undefined && pad.buttons.has(dir) && now >= pad.repeatAt) {
    act(NAMES[dir], id);
    pad.repeatAt = now + REPEAT_MS;
  }
  if (pad.buttons.has(BUTTON.back) && !current.has(BUTTON.back)) stopFreshHold(id);
  pad.buttons = current;
  held.set(id, pad);
}

function poll(now) {
  updatePads();
  tickFreshHold();
  tickPadCheck(now);
  if (serverPads) {
    for (const p of serverPads) update(`server:${p.id}`, now, new Set(p.pressed));
  } else {
    for (const gp of navigator.getGamepads?.() || []) {
      if (!gp) continue;
      const pressed = gp.buttons.flatMap((b, i) => (b.pressed ? [i] : []));
      update(`browser:${gp.index}`, now, buttonsOf(pressed, gp.axes));
    }
  }
  requestAnimationFrame(poll);
}
requestAnimationFrame(poll);

const live = new Live({
  onMessage: (msg) => {
    // Our game has the TV now: start over behind it, so the machine is ready the moment it ends.
    if (msg.type === "get_ready") return location.reload();
    if (msg.type === "here") return void wake();   // back on the TV: not dimmed, however long the game was
    if (msg.type === "state" && !starting) followNight(msg.state, "roulette", live);
    if (msg.type !== "pads") return;
    serverPads = msg.pads;
    // A controller that went off can't let go of its buttons: forget what it held.
    const on = new Set(serverPads.map((p) => `server:${p.id}`));
    for (const id of [...held.keys()]) {
      if (on.has(id)) continue;
      held.delete(id);
      if (freshHold) stopFreshHold(id);
    }
    // Act on each message as it comes: a quick tap can press and release between frames.
    const now = performance.now();
    for (const p of serverPads) update(`server:${p.id}`, now, new Set(p.pressed));
  },
});
live.start();

document.body.classList.toggle("rl-cabinet", LOOK === "cabinet");
window.addEventListener("resize", () => !spinning && draw());
loadGames();
