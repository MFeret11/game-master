// Challenge Roulette on the TV: pick a kind of game, pull the arm, play what the reel stops on.
//
// Screens:
//   formats     what kind of challenge: 1 v 1, 2 v 2 or a four-player free-for-all.
//               Only games that suit it (howto.yaml formats) go on the wheels.
//               The last one picked starts highlighted. B (twice) quits.
//               Holding Back (Select) for FRESH_HOLD_MS starts fresh: every played
//               game comes back. A countdown shows while it is held.
//   wheel       a slot-machine reel, readable from the couch. Picking a format opens
//               the reel of its categories (in 2 v 2 and free-for-all, small ones
//               share a row: MERGES); where it stops, that category's games' reel
//               spins next (A on a category goes straight there, no spin).
//               Up/down looks through the rows, A picks the one in the bar, X pulls
//               the arm and the reel spins onto one at random. The first pull is free;
//               pulling again uses one of RESPINS. Y goes back a step: from a game
//               reel to the categories, from the categories to the formats.
//               The winner card: A plays it now, B goes back to the reel.
//               With no press it plays by itself after AUTO_PLAY_S seconds.
//               A series (Mario Kart, Halo...) is one row; its card lists its
//               games: up/down picks one (a random one to start), X picks one at
//               random with a short shuffle, A plays it.
//               The card counts the controllers that are on: most emulators only see
//               controllers that were awake when the game started, so the countdown
//               waits until enough are (PADS_NEEDED). A still starts it right away.
//
// Games already played are crossed off and the reel never stops on them until
// their whole category has had a turn, and Any never stops on the last game's
// category twice in a row (the server keeps track).
//
// Any controller drives it (no roles, unlike Peril). Controllers come from the
// browser and, on a console, from the server (gamepads.py) over the WebSocket.
// Keyboard: arrows, Enter = A, Escape/Backspace = B, X, Y, Tab = Back (hold it).
//
// Playing a game asks the server, which hands off to batocera/gm-chain and
// closes this screen; the roulette opens again when the game ends.

import { h, Live } from "/static/live.js";
import { sounds } from "/static/sounds.js";

const AUTO_PLAY_S = 10;
const AUTO_PLAY_HOWTO_S = 20;   // longer when there are steps to read
const SPIN_MS = 9000;
const HANDOFF_MS = 2000;         // how long a category that Any landed on stays up
const HANDOFF_CHOICE_MS = 6000;  // ...when it can still be respun, so there's time to choose
const RESPINS = 2;               // spins again allowed on each wheel: categories, then games
const MIN_ROWS = 24;              // names that pass the bar at least, before slowing onto the winner
const LAPS = 3;                  // ...or this many times round a short list, whichever is more
const WIND_UP = 0.12;            // share of the spin spent getting up to speed: a heavy reel starts slowly
const REEL_ROWS = 5;             // names showing on the reel; the middle one is in the bar
const LONG_NAME = 26;            // characters: longer names get smaller letters to fit their row
const MOVE_MS = 140;             // up/down slides the reel one name
const LEVER_MS = 1300;           // the arm's wind-up, slam down and spring back
const LEVER_SPIN_AT = 0.42;       // share of it when the arm hits bottom and the reel lets go
// Blood red and black, gold lettering: it should feel like everything rides on it.
const TENSE_AT = 0.5;             // share of the spin after which the room darkens and the heart beats
const HEARTBEAT_MS = 850;
const BUTTON = { a: 0, b: 1, x: 2, y: 3, back: 8, start: 9, up: 12, down: 13, left: 14, right: 15 };
const FRESH_HOLD_MS = 5000;     // Select held this long on the first two screens starts fresh
const SHUFFLE_MS = 1400, SHUFFLE_STEP_MS = 90;   // X on a series: how long the random pick flickers
const STICK = 0.6;
const REPEAT_FIRST_MS = 380, REPEAT_MS = 130;

const FORMATS = [
  { id: "1v1", name: "1 v 1", note: "Head to head" },
  { id: "2v2", name: "2 v 2", note: "Two teams of two" },
  { id: "ffa", name: "Free-for-all", note: "Four players, no teams" },
];
// Small categories share a slice in the four-player formats, so each category on
// the wheel has a fair number of games. Names are the challenges folder names.
const MERGES = {
  "2v2": [{ name: "Racing & Shooters", of: ["Racing", "Shooters"] },
          { name: "Minigames & Puzzle", of: ["Minigames", "Puzzle"] }],
  ffa: [{ name: "Racing & Shooters", of: ["Racing", "Shooters"] },
        { name: "Minigames & Puzzle", of: ["Minigames", "Puzzle"] }],
};
const FORMAT_KEY = "gm-roulette-format";   // localStorage: the last format picked
const PADS_NEEDED = { "1v1": 2, "2v2": 4, ffa: 4 };   // controllers that must be on before a game starts by itself

const $ = (id) => document.getElementById(id);

let categories = [];    // [{ name, image, games: [{ name, image, played, versions: [...] }] }]
let canPlay = false;
let lastCategory = null; // the category of the last game played: Any skips it once
let screen = "formats";
let format = null;      // the FORMATS id picked on the first screen
let formatFocus = Math.max(0, FORMATS.findIndex((f) => f.id === localStorage.getItem(FORMAT_KEY)));
let pool = [];          // the reel's rows, in order: [{ name, image, category, game, out }] (out: can't be spun to)
let poolName = "";
let playedNames = [];   // games of the wheel's category already played, listed beside it
let reelPos = 0;        // the row in the bar; fractional while the reel moves
let moving = null;      // up/down slide: its animation frame
let pulled = false;     // the arm was pulled on this reel: pulling again uses a respin
let spinning = false;
let winner = null;      // index into pool once the reel stops or a row is picked
let version = 0;        // the highlighted game of a series that won
let countdown = null;   // { left (ms), last (time of the last tick), timer }; stands still while controllers are missing
let quitArmed = 0;      // time of the first B on the formats screen
let starting = false;
let freshHold = null;    // Select being held to start fresh: { source, since }
let shuffling = null;    // X picked a random game of a series: its timer
let handoff = null;     // timer from a category's slice to its own wheel
let respins = { category: 0, game: 0 };   // spins again left on each wheel

// Data ---------------------------------------------------------------------------

async function loadGames() {
  try {
    const r = await fetch("/api/roulette", { cache: "no-store" });
    const data = await r.json();
    categories = data.categories || [];
    canPlay = !!data.can_play;
    lastCategory = data.last_category || null;
  } catch {
    categories = [];
  }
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

function chooseFormat(i) {
  format = FORMATS[i].id;
  formatFocus = i;
  localStorage.setItem(FORMAT_KEY, format);
  sounds.press();
  toCategories();
}

// The reel of the format's categories, with fresh respins.
function toCategories() {
  respins = { category: RESPINS, game: RESPINS };
  categoryWheel();
  screen = "wheel";
  draw();
}

// The categories spin first, then that category's games: a category with
// more games isn't picked more often. The last game's category shows but the
// reel never stops on it.
function categoryWheel() {
  const all = shown().map((c, i) => ({ name: c.name, image: c.image, members: c.members, pick: i }));
  const skip = all.some((c) => !c.members.includes(lastCategory));
  pool = all.map((c) => ({ ...c, out: skip && c.members.includes(lastCategory) }));
  poolName = FORMATS.find((f) => f.id === format).name;
  playedNames = [];
  startReel();
}

// Every game of the category is on the reel; played ones are crossed off and
// the reel never stops on them. Once all that suit the format have been
// played, they all count again. i is the category's place among those shown.
function gameWheel(i) {
  const cat = shown()[i];
  const all = cat.games.map((g) => ({ ...g, category: g.cat, game: g.index }));
  const fresh = all.some((g) => !g.played);
  pool = all.map((g) => ({ ...g, out: fresh && !!g.played }));
  poolName = cat.name;
  playedNames = pool.filter((g) => g.out).map((g) => g.name);
  startReel();
}

// The bar starts on the first row the reel could stop on.
function startReel() {
  winner = null;
  pulled = false;
  reelPos = Math.max(0, pool.findIndex((g) => !g.out));
}

const cursor = () => ((Math.round(reelPos) % pool.length) + pool.length) % pool.length;

function sideText() {
  if (pool[0]?.pick !== undefined) return `${pool.length} kinds of game`;
  const out = pool.filter((g) => g.out).length;
  return out ? `${gamesText(pool.length - out)} left \u00b7 ${out} played` : gamesText(pool.length);
}

const versions = () => (winner === null ? [] : pool[winner].versions || []);

function stopHandoff() {
  clearTimeout(handoff);
  handoff = null;
}

// Drawing ------------------------------------------------------------------------

function draw() {
  const main = $("main");
  main.replaceChildren();
  if (screen === "formats") drawFormats(main);
  else drawWheelScreen(main);
}

// Start fresh is out of the way: a faint corner note, and Select must be held
// for FRESH_HOLD_MS, counting down on screen, so it can't happen by accident.
function resetQuestion() {
  return [h("p", { class: "rl-fresh-hint" }, "Hold Select 5 s to start fresh"),
    freshHold ? h("div", { class: "ask" }, h("div", { class: "ask-box" },
      h("p", { class: "ask-question" }, "Keep holding Select to start fresh"),
      h("p", { class: "rl-count rl-fresh-count" }, freshText()),
      h("p", { class: "rl-sub" }, "Every game already played comes back to the wheel. Let go to cancel."))) : null]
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
  if (screen !== "formats") { freshHold = null; return; }
  if (freshLeft() <= 0) {
    freshHold = null;
    draw();
    startFresh();
    return;
  }
  const count = document.querySelector(".rl-fresh-count");
  if (count) count.textContent = freshText();
}

function drawFormats(main) {
  if (!categories.length) {
    main.append(h("div", { class: "rl-empty" },
      h("h1", {}, "No challenge games yet"),
      h("p", {}, "Set GM_CHALLENGES to a folder with one subfolder per kind of game.")));
    help("B Quit");
    return;
  }
  main.append(
    h("h1", { class: "rl-title" }, "Challenge Roulette"),
    h("p", { class: "rl-sub" }, "What kind of challenge?"),
    ...resetQuestion(),
    h("div", { class: "rl-tiles rl-formats" }, ...FORMATS.map((f, i) => {
      const count = suiting(f.id).reduce((n, c) => n + c.games.length, 0);
      return h("button", { class: `rl-tile rl-format${i === formatFocus ? " focus" : ""}`, onclick: () => chooseFormat(i) },
        h("span", { class: "rl-tile-name" }, f.name),
        h("span", { class: "rl-format-note" }, f.note),
        h("span", { class: "rl-tile-count" }, gamesText(count)));
    })));
  help(Date.now() - quitArmed < 3000 ? "Press B again to leave" : "A Pick   B Quit");
}

function drawWheelScreen(main) {
  main.append(h("div", { class: "rl-stage" },
    h("div", { class: "rl-side" },
      h("h1", { class: "rl-title small" }, poolName),
      h("p", { class: "rl-sub" }, sideText()),
      playedNames.length ? h("div", { class: "rl-played" },
        h("p", { class: "rl-played-title" }, "Already played"),
        h("ul", {}, ...playedNames.map((n) => h("li", {}, n)))) : null),
    h("div", { class: "rl-machine" },
      h("div", { class: "rl-reel" }, h("div", { class: "rl-reel-rows" }),
        h("div", { class: "rl-bar" }), h("div", { class: "rl-arrow l" }), h("div", { class: "rl-arrow r" })),
      h("div", { class: "rl-lever" }, h("div", { class: "rl-lever-arm" }, h("div", { class: "rl-lever-knob" })),
        h("div", { class: "rl-lever-base" })))));
  paintReel();
  if (winner !== null && !spinning) main.append(winnerCard(pool[winner]));
  const yText = wheelKind() === "category" ? "Y Formats" : "Y Categories";
  if (spinning) help("");
  else if (handoff) help(`A Spin its games   B Back to the reel   ${yText}`);
  else if (winner !== null) {
    const choose = versions().length ? "\u2191\u2193 Choose   X Random   " : "";
    help(`${choose}${canPlay ? "A Play now   " : ""}B Back to the reel   ${yText}`);
  }
  else help(`\u2191\u2193 Look   A Pick this one   ${pullHelp()}   ${yText}`.replace(/ {4,}/g, "   "));
}

function pullHelp() {
  if (!pulled) return "X Pull the arm";
  return respins[wheelKind()] ? `X Pull again (${respins[wheelKind()]} left)` : "";
}

const wheelKind = () => (pool[0]?.pick !== undefined ? "category" : "game");

// The reel's rows around reelPos, wrapping round like a real reel. Redrawn on
// every frame of a spin: only REEL_ROWS + 2 small rows.
function paintReel() {
  const rows = document.querySelector(".rl-reel-rows");
  if (!rows || !pool.length) return;
  const n = pool.length, mid = Math.floor(REEL_ROWS / 2);
  const first = Math.floor(reelPos) - mid - 1;
  const out = [];
  for (let k = first; k <= first + REEL_ROWS + 1; k++) {
    const i = ((k % n) + n) % n, g = pool[i];
    const off = k - reelPos;   // rows from the bar: 0 is in it
    out.push(h("div", {
      class: `rl-row${i % 2 ? " dark" : ""}${g.out ? (g.pick !== undefined ? " skip" : " out") : ""}${Math.abs(off) < 0.5 ? " in-bar" : ""}${g.name.length > LONG_NAME ? " long" : ""}`,
      style: `top: calc(var(--row) * ${off + mid}); opacity: ${Math.max(0.25, 1 - Math.abs(off) * 0.28)}`,
    }, h("span", {}, g.name)));
  }
  rows.replaceChildren(...out);
}

// Up/down slides the reel one name, wrapping round.
function moveReel(by) {
  if (!pool.length) return;
  cancelAnimationFrame(moving);
  const from = reelPos, to = Math.round(reelPos) + by, t0 = performance.now();
  sounds.move();
  const frame = (now) => {
    const p = Math.min(1, (now - t0) / MOVE_MS);
    reelPos = from + (to - from) * (1 - (1 - p) * (1 - p));
    paintReel();
    if (p < 1) moving = requestAnimationFrame(frame);
    else { reelPos = ((to % pool.length) + pool.length) % pool.length; moving = null; paintReel(); }
  };
  moving = requestAnimationFrame(frame);
}

// A picks the row in the bar, as if the reel had stopped there.
function pickRow() {
  cancelAnimationFrame(moving);
  moving = null;
  reelPos = cursor();
  land(cursor(), false);
}

function winnerCard(g) {
  return h("div", { class: "rl-winner" }, h("div", { class: "rl-winner-card" }, ...cardContents(g)));
}

// A series shows its games as a list, with the highlighted one's art and steps.
function cardContents(g) {
  const list = g.versions || [];
  const shown = list.length ? list[version] : g;
  return [
    shown.image || g.image ? h("img", { src: shown.image || g.image, alt: "" }) : null,
    h("div", { class: "rl-winner-text" },
      h("p", { class: "rl-sub" }, g.pick !== undefined ? "Fate chose" : "The reel has spoken"),
      h("h2", {}, g.name),
      list.length ? h("ul", { class: "rl-versions" }, ...list.map((v, i) =>
        h("li", { class: i === version ? "focus" : "" }, v.name))) : null,
      shown.tagline || g.tagline ? h("p", { class: "rl-tagline" }, shown.tagline || g.tagline) : null,
      shown.mode ? h("p", { class: "rl-mode" }, `Play: ${shown.mode}`) : null,
      shown.steps?.length ? h("ol", { class: "rl-steps" }, ...shown.steps.map((t) => h("li", {}, t))) : null,
      g.pick === undefined ? h("p", { class: `rl-pads${padsReady() ? " ready" : ""}` }, padsText()) : null,
      canPlay && countdown ? h("p", { class: "rl-count" }, countdownText()) : null),
  ];
}

// Moving through a series' games refills the card in place: redrawing it would
// replay its slam-down animation.
function moveVersion(by) {
  const n = versions().length;
  if (n < 2) return;
  version = (version + by + n) % n;
  sounds.move();
  if (canPlay) startCountdown();
  document.querySelector(".rl-winner-card")?.replaceChildren(...cardContents(pool[winner]));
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
  const card = () => document.querySelector(".rl-winner-card");
  const tick = () => {
    step += 1;
    version = step >= steps ? target : (version + 1) % n;
    card()?.replaceChildren(...cardContents(pool[winner]));
    if (step < steps) {
      sounds.move();
      shuffling = setTimeout(tick, SHUFFLE_STEP_MS + step * 4);   // slows as it goes
      return;
    }
    shuffling = null;
    sounds.lockIn();
    if (canPlay) startCountdown();
    card()?.replaceChildren(...cardContents(pool[winner]));
  };
  shuffling = setTimeout(tick, SHUFFLE_STEP_MS);
}

function countdownText() {
  if (!padsReady()) return "Waiting for controllers…   A starts anyway";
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
  return `${n} of ${need} controllers on: everyone press the center button`;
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
}

function help(text) {
  $("help").textContent = text;
}

function toast(text, ms = 2500) {
  const t = $("toast");
  t.textContent = text;
  t.classList.add("show");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => t.classList.remove("show"), ms);
}

// The wheel ----------------------------------------------------------------------

// X pulls the arm: it swings down and springs back, and the reel spins and
// slows onto a row it can stop on. The first pull on a reel is free; after
// that each one uses a respin.
function pull() {
  if (spinning || starting || !pool.length) return;
  const kind = wheelKind();
  if (pulled) {
    if (!respins[kind]) return;
    respins[kind] -= 1;
  }
  pulled = true;
  const lever = document.querySelector(".rl-lever");
  lever?.classList.remove("pull");
  void lever?.offsetWidth;   // restart the animation
  lever?.classList.add("pull");
  sounds.lever();
  spinning = true;
  help("");
  setTimeout(() => {   // the arm hits bottom: the machine jolts and the reel lets go
    const machine = document.querySelector(".rl-machine");
    machine?.classList.remove("jolt");
    void machine?.offsetWidth;
    machine?.classList.add("jolt");
    spin();
  }, LEVER_MS * LEVER_SPIN_AT);
}

function spin() {
  stopCountdown();
  cancelAnimationFrame(moving);
  moving = null;
  const n = pool.length;
  const can = pool.map((g, i) => (g.out ? -1 : i)).filter((i) => i >= 0);
  const target = can[Math.floor(Math.random() * can.length)];
  const from = reelPos;
  // Always down the reel, past at least MIN_ROWS names (or LAPS times round).
  let to = Math.floor(from) + Math.max(MIN_ROWS, LAPS * n);
  to += (((target - to) % n) + n) % n;
  spinning = true;
  winner = null;
  help("");   // not draw(): that would cut the arm's swing short
  sounds.rumble();
  let nextBeat = 0;
  const t0 = performance.now();
  let lastRow = Math.round(from);
  const frame = (now) => {
    const p = Math.min(1, (now - t0) / SPIN_MS);
    reelPos = from + (to - from) * heavyEase(p);
    paintReel();
    const cur = Math.round(reelPos);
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
    reelPos = target;
    spinning = false;
    document.body.classList.remove("tense");
    land(target, true);
  };
  requestAnimationFrame(frame);
}

// The reel stopped on row i (spun: with the boom and flash), or A picked it.
function land(i, spun) {
  winner = i;
  version = Math.floor(Math.random() * (pool[i].versions?.length || 1));
  if (spun) {
    sounds.boom();
    document.body.append(h("div", { class: "rl-flash", onanimationend: (e) => e.target.remove() }));
  } else sounds.lockIn();
  const pick = pool[i].pick;
  if (pick !== undefined) {
    // A category: show it for a moment, then spin its games (A goes now).
    if (spun) handoff = setTimeout(() => toGames(pick), HANDOFF_CHOICE_MS);
    else { winner = null; return toGames(pick, false); }
  } else if (canPlay) startCountdown();
  draw();
}

// Off to a category's games: spun there by Any, or picked by hand (no spin).
function toGames(ci, spinIt = true) {
  stopHandoff();
  gameWheel(ci);
  draw();
  if (spinIt) pull();
}

// A heavy reel: speed builds over WIND_UP, then fades away slowly (speed
// falls with the square of the time left), so it creeps the last slices.
// Returns how far along the spin is, 0..1, for p = share of SPIN_MS gone.
function heavyEase(p) {
  const r = WIND_UP;
  const top = 1 / (r / 2 + (1 - r) / 3);   // top speed that makes the whole spin cover 1
  if (p < r) return (top * p * p) / (2 * r);
  const q = (p - r) / (1 - r);              // 0..1 through the slowing part
  return top * (r / 2 + ((1 - r) * (1 - Math.pow(1 - q, 3))) / 3);
}

function startCountdown() {
  stopCountdown();
  const g = pool[winner];
  const seconds = g?.steps?.length || g?.versions?.length ? AUTO_PLAY_HOWTO_S : AUTO_PLAY_S;
  countdown = { left: seconds * 1000, last: Date.now() };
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
  if (winner === null || starting) return;
  if (!canPlay) return toast("Games start only from the console.");
  starting = true;
  const g = pool[winner];
  const v = g.versions?.length ? g.versions[version].index : null;
  help("");
  toast(`Starting ${v === null ? g.name : g.versions[version].name}…`, 20000);
  sounds.lockIn();
  try {
    const r = await fetch("/api/roulette/play", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ category: g.category, game: g.game, version: v }),
    });
    if (!r.ok) throw new Error((await r.json()).message || "Couldn't start it.");
  } catch (e) {
    starting = false;
    toast(e.message || "Couldn't start it.");
    draw();
  }
}

// Input --------------------------------------------------------------------------

function act(button, source = "keys") {
  if (starting) return;
  if (freshHold) return;   // nothing else while Select is held for a fresh start
  if (screen === "formats") {
    const n = FORMATS.length;
    if (button === "left" || button === "up") moveFormat(-1, n);
    else if (button === "right" || button === "down") moveFormat(1, n);
    else if (button === "a") { if (categories.length) chooseFormat(formatFocus); }
    else if (button === "back") startFreshHold(source);
    else if (button === "b" || button === "start") {
      if (Date.now() - quitArmed < 3000) return quit();
      quitArmed = Date.now();
      sounds.back();
      draw();
      setTimeout(draw, 3100);
    }
    return;
  }
  if (spinning) return;
  if (button === "y") return goBack();   // straight back a step, whatever the reel shows
  if (handoff) {
    if (button === "a") return toGames(pool[winner].pick);
    if (button === "b") return closeCard();
    if (button === "back" || button === "start") return goBack();
    return;
  }
  if (shuffling) return;
  if (winner !== null) {   // the winner card
    if (button === "x") return shuffleVersion();
    if (button === "up" || button === "down") return moveVersion(button === "up" ? -1 : 1);
    if (button === "a") return canPlay ? play() : toast("Games start only from the console.");
    if (button === "b") return closeCard();
    if (button === "back" || button === "start") return goBack();
    return;
  }
  if (button === "up" || button === "down") return moveReel(button === "up" ? -1 : 1);
  if (button === "a") return pickRow();
  if (button === "x") return pull();
  if (button === "b" || button === "back" || button === "start") return goBack();
}

// B on the winner card: back to the reel, still on that row.
function closeCard() {
  stopCountdown();
  stopHandoff();
  winner = null;
  sounds.back();
  draw();
}

// Y (or B on a reel): from a game reel back to the categories reel, from
// there back to the formats.
function goBack() {
  stopCountdown();
  clearTimeout(shuffling);
  shuffling = null;
  document.body.classList.remove("tense");
  stopHandoff();
  winner = null;
  sounds.back();
  if (wheelKind() === "game") return toCategories();
  screen = "formats";
  draw();
}

function moveFormat(by, n) {
  const next = formatFocus + by;
  if (next < 0 || next >= n) return;
  formatFocus = next;
  sounds.move();
  draw();
}

async function startFresh() {
  try {
    const r = await fetch("/api/roulette/reset", { method: "POST" });
    if (!r.ok) throw new Error((await r.json()).message);
    sounds.lockIn();
    toast("Fresh start: every game is back on the wheel.");
  } catch (e) {
    toast(e.message || "Couldn't start fresh.");
  }
  await loadGames();
}

async function quit() {
  toast("Closing Game Master…", 10000);
  await fetch("/api/quit", { method: "POST" }).catch(() => {});
}

// Keyboard
document.addEventListener("keydown", (e) => {
  const button = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down",
    Enter: "a", " ": "a", Escape: "b", Backspace: "b", Tab: "back", x: "x", y: "y" }[e.key];
  if (!button) return;
  e.preventDefault();
  if (!e.repeat) act(button);
});
document.addEventListener("keyup", (e) => { if (e.key === "Tab") stopFreshHold("keys"); });

// Controllers: the same press arriving from the browser and the server counts once,
// because only one source is used once the server sends any controller list.
const held = new Map();   // source id -> { buttons: Set, repeatAt, dir }
let serverPads = null;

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
    if (msg.type !== "pads") return;
    serverPads = msg.pads;
    // Act on each message as it comes: a quick tap can press and release between frames.
    const now = performance.now();
    for (const p of serverPads) update(`server:${p.id}`, now, new Set(p.pressed));
  },
});
live.start();

window.addEventListener("resize", () => !spinning && draw());
loadGames();
