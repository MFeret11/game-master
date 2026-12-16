// Challenge Roulette on the TV: pick a kind of game, spin the wheel, play what it lands on.
//
// Screens:
//   formats     what kind of challenge: 1 v 1, 2 v 2 or a four-player free-for-all.
//               Only games that suit it (howto.yaml formats) go on the wheels.
//               The last one picked starts highlighted. B (twice) quits.
//   categories  "Any" plus one tile per category that has games for the format.
//               D-pad moves, A picks, B goes back to the formats.
//               Back (Select) asks to start fresh, on either screen: every played game comes back.
//   wheel       A spins. Once it stops, the winner shows big: A plays it now,
//               B spins again (RESPINS times), Back returns to the categories.
//               With no press it plays by itself after AUTO_PLAY_S seconds.
//               After Any, the category it lands on can be respun too
//               (RESPINS times, separately): A spins its games, B spins again.
//               A series (Mario Kart, Street Fighter...) is one slice; its card
//               lists its games: up/down picks one (a random one to start), A plays it.
//               The card counts the controllers that are on: most emulators only see
//               controllers that were awake when the game started, so the countdown
//               waits until enough are (PADS_NEEDED). A still starts it right away.
//
// Games already played sit out of the wheel until their whole category has had
// a turn, and Any never lands on the last game's category twice in a row (the
// server keeps track).
//
// Any controller drives it (no roles, unlike Peril). Controllers come from the
// browser and, on a console, from the server (gamepads.py) over the WebSocket.
// Keyboard: arrows, Enter = A, Escape/Backspace = B, Tab = Back.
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
const TURNS = 4;                 // full turns before slowing onto the winner
const WIND_UP = 0.12;            // share of the spin spent getting up to speed: a heavy wheel starts slowly
const LABEL_MAX = 30;            // characters of a game's name on its slice, at most
const MIN_FONT = 16, MAX_FONT = 34;   // px, before the screen's pixel ratio
// Blood red and black, gold lettering: it should feel like everything rides on it.
const SLICE_COLORS = ["#a3122a", "#17121c", "#5e0b1a"];
const LABEL_COLORS = ["#ffe7c2", "#ffd23f", "#ffe7c2"];
const BULBS = 28;                 // lights around the rim
const TENSE_AT = 0.5;             // share of the spin after which the room darkens and the heart beats
const HEARTBEAT_MS = 850;
const BUTTON = { a: 0, b: 1, back: 8, start: 9, up: 12, down: 13, left: 14, right: 15 };
const STICK = 0.6;
const REPEAT_FIRST_MS = 380, REPEAT_MS = 130;

const FORMATS = [
  { id: "1v1", name: "1 v 1", note: "Head to head" },
  { id: "2v2", name: "2 v 2", note: "Two teams of two" },
  { id: "ffa", name: "Free-for-all", note: "Four players, no teams" },
];
const FORMAT_KEY = "gm-roulette-format";   // localStorage: the last format picked
const PADS_NEEDED = { "1v1": 2, "2v2": 4, ffa: 4 };   // controllers that must be on before a game starts by itself

const $ = (id) => document.getElementById(id);

let categories = [];    // [{ name, image, games: [{ name, image, played, versions: [...] }] }]
let canPlay = false;
let lastCategory = null; // the category of the last game played: Any skips it once
let screen = "formats";
let format = null;      // the FORMATS id picked on the first screen
let formatFocus = Math.max(0, FORMATS.findIndex((f) => f.id === localStorage.getItem(FORMAT_KEY)));
let focus = 0;          // the highlighted category tile (0 = Any)
let pool = [];          // the wheel's games: [{ name, image, category, game }]
let poolName = "";
let angle = 0;          // the wheel's rotation, radians
let spinning = false;
let winner = null;      // index into pool once the wheel stops
let version = 0;        // the highlighted game of a series that won
let countdown = null;   // { left (ms), last (time of the last tick), timer }; stands still while controllers are missing
let quitArmed = 0;      // time of the first B on the formats screen
let starting = false;
let confirmReset = false; // the "Start fresh?" question is up
let fromAny = false;    // picked Any: the first wheel is categories, so each is equally likely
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

// The categories and games that suit a format, keeping each one's place in the
// full list (the server's indexes for playing it). A series keeps only the
// games that suit, each with its own index as `index`.
function suiting(id) {
  const fits = (g) => !g.formats || g.formats.includes(id);
  return categories.map((c, ci) => ({
    ...c, index: ci,
    games: c.games.map((g, gi) => ({
      ...g, index: gi,
      versions: (g.versions || []).map((v, vi) => ({ ...v, index: vi })).filter(fits),
    })).filter(fits),
  })).filter((c) => c.games.length);
}

const shown = () => suiting(format);
const gamesText = (n) => `${n} game${n === 1 ? "" : "s"}`;

function tiles() {
  const cats = shown();
  const all = cats.reduce((n, c) => n + c.games.length, 0);
  return [{ name: "Any", count: all, image: null, any: true },
    ...cats.map((c, i) => ({ name: c.name, count: c.games.length, image: c.image, pick: i }))];
}

function chooseFormat(i) {
  format = FORMATS[i].id;
  formatFocus = i;
  localStorage.setItem(FORMAT_KEY, format);
  focus = 0;
  screen = "categories";
  sounds.press();
  draw();
}

function choose(i) {
  const t = tiles()[i];
  if (!t || !t.count) return;
  fromAny = !!t.any;
  respins = { category: RESPINS, game: RESPINS };
  if (fromAny) categoryWheel();
  else gameWheel(t.pick);
  angle = 0;
  screen = "wheel";
  sounds.press();
  draw();
}

// Any spins the categories first, then that category's games: a category with
// more games isn't picked more often.
function categoryWheel() {
  const all = shown().map((c, i) => ({ name: c.name, image: c.image, pick: i }));
  const fresh = all.filter((c) => c.name !== lastCategory);
  pool = fresh.length ? fresh : all;
  poolName = "Any game";
  winner = null;
}

// Played games sit out; once all that suit the format have been played, they all come back.
// i is the category's place among those shown for the format.
function gameWheel(i) {
  const cat = shown()[i];
  const all = cat.games.map((g) => ({ ...g, category: cat.index, game: g.index, of: cat.games.length }));
  const fresh = all.filter((g) => !g.played);
  pool = fresh.length ? fresh : all;
  poolName = cat.name;
  winner = null;
}

function sideText() {
  if (pool[0]?.pick !== undefined) return `${pool.length} kinds of game`;
  const out = (pool[0]?.of || 0) - pool.length;
  return out > 0 ? `${gamesText(pool.length)} left \u00b7 ${out} played` : gamesText(pool.length);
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
  else if (screen === "categories") drawCategories(main);
  else drawWheelScreen(main);
}

function resetQuestion() {
  return confirmReset ? [h("div", { class: "ask" }, h("div", { class: "ask-box" },
    h("p", { class: "ask-question" }, "Start fresh? Every game already played comes back to the wheel."),
    h("p", { class: "rl-sub", style: "white-space: pre" }, "A Start fresh      B Cancel")))] : [];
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
  if (confirmReset) help("");
  else help(Date.now() - quitArmed < 3000 ? "Press B again to leave" : "A Pick   Select Start fresh   B Quit");
}

function drawCategories(main) {
  const list = tiles();
  focus = Math.min(focus, list.length - 1);
  const picked = FORMATS.find((f) => f.id === format);
  main.append(
    h("h1", { class: "rl-title" }, "Challenge Roulette"),
    h("p", { class: "rl-sub" }, `${picked.name} \u00b7 Pick what you're fighting over`),
    ...resetQuestion(),
    h("div", { class: "rl-tiles" }, ...list.map((t, i) =>
      h("button", { class: `rl-tile${i === focus ? " focus" : ""}${t.any ? " any" : ""}`, onclick: () => choose(i) },
        // The category's own art names it; tiles without art show the name instead.
        t.image ? h("img", { src: t.image, alt: t.name }) : h("span", { class: "rl-tile-name" }, t.any ? "ANY" : t.name),
        h("span", { class: "rl-tile-count" }, gamesText(t.count))))));
  if (confirmReset) help("");
  else help("A Pick   Select Start fresh   B Back");
}

function drawWheelScreen(main) {
  const size = Math.min(window.innerHeight * 0.82, window.innerWidth * 0.5);
  const canvas = h("canvas", { class: "rl-wheel", width: size * devicePixelRatio, height: size * devicePixelRatio });
  canvas.style.width = canvas.style.height = `${size}px`;
  main.append(h("div", { class: "rl-stage" },
    h("div", { class: "rl-side" },
      h("h1", { class: "rl-title small" }, poolName),
      h("p", { class: "rl-sub" }, sideText())),
    h("div", { class: "rl-wheel-wrap" }, h("div", { class: "rl-pointer" }), canvas)));
  paintWheel(canvas);
  if (winner !== null && !spinning) main.append(winnerCard(pool[winner]));
  if (spinning) help("");
  else if (handoff) help(respins.category ? `A Spin its games   ${respinHelp("category")}   Back Categories` : "");
  else if (winner !== null) {
    const choose = versions().length ? "\u2191\u2193 Choose   " : "";
    help(`${choose}${canPlay ? "A Play now   " : ""}${respinHelp("game")}   Back Categories`.trim());
  }
  else help("A Spin   B Categories");
}

function respinHelp(wheel) {
  return respins[wheel] ? `B Spin again (${respins[wheel]} left)` : "";
}

function paintWheel(canvas) {
  const ctx = canvas.getContext("2d");
  const s = canvas.width, r = s / 2 - 12 * devicePixelRatio;   // room for the rim's bulbs
  const n = pool.length, slice = (Math.PI * 2) / n;
  ctx.clearRect(0, 0, s, s);
  ctx.save();
  ctx.translate(s / 2, s / 2);
  ctx.rotate(angle);
  for (let i = 0; i < n; i++) {
    // Slice i is centered at the top (under the pointer) when angle = -i * slice.
    const a0 = -Math.PI / 2 + i * slice - slice / 2;
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.arc(0, 0, r, a0, a0 + slice);
    ctx.closePath();
    // Red and black take turns; an odd count ends on dark red so no two neighbors match.
    const c = n % 2 === 1 && i === n - 1 ? 2 : i % 2;
    ctx.fillStyle = SLICE_COLORS[c];
    ctx.fill();
    ctx.strokeStyle = "rgba(255,210,63,.55)";
    ctx.lineWidth = 2 * devicePixelRatio;
    ctx.stroke();
    ctx.save();
    ctx.rotate(a0 + slice / 2);
    const { label, font } = fitLabel(ctx, i, r, slice);
    ctx.font = font;
    ctx.fillStyle = LABEL_COLORS[c];
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    ctx.fillText(label, r - 16 * devicePixelRatio, 0);
    ctx.restore();
  }
  ctx.restore();
  paintRim(ctx, s / 2, r);
  ctx.beginPath();
  ctx.arc(s / 2, s / 2, r * 0.12, 0, Math.PI * 2);
  ctx.fillStyle = "#17121c";
  ctx.fill();
  ctx.lineWidth = 4 * devicePixelRatio;
  ctx.strokeStyle = "#ffd23f";
  ctx.stroke();
}

// A gold rim with bulbs. While spinning they chase around; at rest every other one is lit.
function paintRim(ctx, c, r) {
  const d = devicePixelRatio;
  ctx.beginPath();
  ctx.arc(c, c, r + 1 * d, 0, Math.PI * 2);
  ctx.lineWidth = 12 * d;
  ctx.strokeStyle = "#b8901f";
  ctx.stroke();
  const step = Math.floor(performance.now() / 90);
  for (let i = 0; i < BULBS; i++) {
    const a = (i / BULBS) * Math.PI * 2;
    const lit = spinning ? (i + step) % 4 === 0 : i % 2 === 0;
    ctx.beginPath();
    ctx.arc(c + Math.cos(a) * (r + 1 * d), c + Math.sin(a) * (r + 1 * d), 5 * d, 0, Math.PI * 2);
    ctx.fillStyle = lit ? "#fff3c4" : "#5a4410";
    ctx.shadowColor = lit ? "#ffd23f" : "transparent";
    ctx.shadowBlur = lit ? 16 * d : 0;
    ctx.fill();
  }
  ctx.shadowBlur = 0;
}

// Each slice's name, fitted between the rim and the hub: shrunk, then shortened.
// Measured once per wheel and size, not on every frame of a spin.
let fitted = { key: "", items: [] };

function fitLabel(ctx, i, r, slice) {
  const key = `${pool.length}:${poolName}:${r}`;
  if (fitted.key !== key) fitted = { key, items: [] };
  if (fitted.items[i]) return fitted.items[i];
  const dpr = devicePixelRatio;
  const room = r * 0.82 - 16 * dpr;
  const family = getComputedStyle(document.body).getPropertyValue("--display") || "sans-serif";
  let px = Math.max(MIN_FONT * dpr, Math.min(MAX_FONT * dpr, r * slice * 0.55));
  let label = pool[i].name;
  if (label.length > LABEL_MAX) label = `${label.slice(0, LABEL_MAX - 1)}…`;
  // Too wide for the slice's length, or too tall for the slice where the text
  // ends (slices narrow toward the hub, so long names need smaller letters).
  const tooBig = () => {
    const width = ctx.measureText(label).width;
    return width > room || px > (r - 16 * dpr - width) * slice * 0.9;
  };
  ctx.font = `800 ${px}px ${family}`;
  while (tooBig() && px > MIN_FONT * dpr) {
    px -= dpr;
    ctx.font = `800 ${px}px ${family}`;
  }
  while (tooBig() && label.length > 4) label = `${label.slice(0, -2)}…`;
  fitted.items[i] = { label, font: ctx.font };
  return fitted.items[i];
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
      h("p", { class: "rl-sub" }, g.pick !== undefined ? "Fate chose" : "The wheel has spoken"),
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

function spin() {
  if (spinning || !pool.length || starting) return;
  stopCountdown();
  const n = pool.length, slice = (Math.PI * 2) / n;
  const target = Math.floor(Math.random() * n);
  const jitter = (Math.random() - 0.5) * slice * 0.6;   // land anywhere inside the slice, not dead center
  const from = angle;
  const base = -target * slice + jitter;
  // Always forward (clockwise), at least TURNS full turns.
  let to = base;
  while (to < from + TURNS * Math.PI * 2) to += Math.PI * 2;
  spinning = true;
  winner = null;
  draw();
  sounds.rumble();
  let nextBeat = 0;
  const canvas = document.querySelector(".rl-wheel");
  const t0 = performance.now();
  let lastSlice = Math.floor((from + slice / 2) / slice);
  const frame = (now) => {
    const p = Math.min(1, (now - t0) / SPIN_MS);
    angle = from + (to - from) * heavyEase(p);
    paintWheel(canvas);
    const cur = Math.floor((angle + slice / 2) / slice);
    if (cur !== lastSlice) {
      lastSlice = cur;
      sounds.clack();
      tickPointer();
    }
    if (p >= TENSE_AT) {
      document.body.classList.add("tense");
      if (now >= nextBeat) {
        sounds.heartbeat();
        nextBeat = now + HEARTBEAT_MS;
      }
    }
    if (p < 1) return requestAnimationFrame(frame);
    angle = to % (Math.PI * 2);
    spinning = false;
    winner = target;
    version = Math.floor(Math.random() * (pool[target].versions?.length || 1));
    document.body.classList.remove("tense");
    sounds.boom();
    document.body.append(h("div", { class: "rl-flash", onanimationend: (e) => e.target.remove() }));
    const pick = pool[target].pick;
    if (pick !== undefined) {
      // A category won: show it for a moment (longer if it can be respun), then spin its games.
      handoff = setTimeout(() => toGames(pick), respins.category ? HANDOFF_CHOICE_MS : HANDOFF_MS);
    } else if (canPlay) startCountdown();
    draw();
  };
  requestAnimationFrame(frame);
}

// The pointer flicks as each peg passes it.
function tickPointer() {
  const p = document.querySelector(".rl-pointer");
  if (!p) return;
  p.classList.remove("tick");
  void p.offsetWidth;   // restart the animation
  p.classList.add("tick");
}

function toGames(ci) {
  stopHandoff();
  gameWheel(ci);
  angle = 0;
  draw();
  spin();
}

// A heavy wheel: speed builds over WIND_UP, then fades away slowly (speed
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

function act(button) {
  if (starting) return;
  if (confirmReset) {
    confirmReset = false;
    if (button === "a") return startFresh();
    sounds.back();
    return draw();
  }
  if (screen === "formats") {
    const n = FORMATS.length;
    if (button === "left" || button === "up") moveFormat(-1, n);
    else if (button === "right" || button === "down") moveFormat(1, n);
    else if (button === "a") { if (categories.length) chooseFormat(formatFocus); }
    else if (button === "back") {
      confirmReset = true;
      sounds.press();
      draw();
    }
    else if (button === "b" || button === "start") {
      if (Date.now() - quitArmed < 3000) return quit();
      quitArmed = Date.now();
      sounds.back();
      draw();
      setTimeout(draw, 3100);
    }
    return;
  }
  if (screen === "categories") {
    const n = tiles().length;
    const cols = columns();
    if (button === "left") move(-1, n);
    else if (button === "right") move(1, n);
    else if (button === "up") move(-cols, n);
    else if (button === "down") move(Math.min(cols, n - 1 - focus), n);   // onto the last row, even if it's short
    else if (button === "a") choose(focus);
    else if (button === "back") {
      confirmReset = true;
      sounds.press();
      draw();
    }
    else if (button === "b" || button === "start") {
      screen = "formats";
      sounds.back();
      draw();
    }
    return;
  }
  if (spinning) return;
  if (handoff) {
    if (button === "a") return toGames(pool[winner].pick);
    if (button === "b") return spinAgain("category");
    if (button === "back" || button === "start") return backToCategories();
    return;
  }
  if (winner !== null && (button === "up" || button === "down")) return moveVersion(button === "up" ? -1 : 1);
  if (button === "a") {
    if (winner === null) return spin();
    return canPlay ? play() : spinAgain("game");
  }
  if (button === "b") {
    if (winner !== null) return spinAgain("game");
    return backToCategories();
  }
  if (button === "back" || button === "start") return backToCategories();
}

// Each wheel can be spun again RESPINS times; after that B does nothing.
function spinAgain(wheel) {
  if (!respins[wheel]) return;
  respins[wheel] -= 1;
  stopHandoff();
  spin();
}

function backToCategories() {
  stopCountdown();
  document.body.classList.remove("tense");
  stopHandoff();
  screen = "categories";
  winner = null;
  sounds.back();
  draw();
}

// Tiles per row, from where they wrapped: up and down move by a row.
function columns() {
  const all = [...document.querySelectorAll(".rl-tile")];
  if (!all.length) return 1;
  return all.filter((t) => t.offsetTop === all[0].offsetTop).length;
}

function moveFormat(by, n) {
  const next = formatFocus + by;
  if (next < 0 || next >= n) return;
  formatFocus = next;
  sounds.move();
  draw();
}

function move(by, n) {
  const next = focus + by;
  if (next < 0 || next >= n) return;
  focus = next;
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
    Enter: "a", " ": "a", Escape: "b", Backspace: "b", Tab: "back" }[e.key];
  if (!button) return;
  e.preventDefault();
  act(button);
});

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

const NAMES = { [BUTTON.a]: "a", [BUTTON.b]: "b", [BUTTON.back]: "back", [BUTTON.start]: "start",
  [BUTTON.up]: "up", [BUTTON.down]: "down", [BUTTON.left]: "left", [BUTTON.right]: "right" };
const DIRS = [BUTTON.up, BUTTON.down, BUTTON.left, BUTTON.right];

function update(id, now, current) {
  const pad = held.get(id) || { buttons: new Set(), repeatAt: 0 };
  for (const b of current) {
    if (!pad.buttons.has(b) && NAMES[b]) {
      act(NAMES[b]);
      if (DIRS.includes(b)) pad.repeatAt = now + REPEAT_FIRST_MS;
    }
  }
  const dir = DIRS.find((b) => current.has(b));
  if (dir !== undefined && pad.buttons.has(dir) && now >= pad.repeatAt) {
    act(NAMES[dir]);
    pad.repeatAt = now + REPEAT_MS;
  }
  pad.buttons = current;
  held.set(id, pad);
}

function poll(now) {
  updatePads();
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
