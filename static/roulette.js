// Challenge Roulette on the TV: pick a kind of game, spin the wheel, play what it lands on.
//
// Screens:
//   categories  "Any" plus one tile per category. D-pad moves, A picks, B (twice) quits.
//   wheel       A spins. Once it stops, the winner shows big: A plays it now,
//               B spins again, Back returns to the categories. With no press it
//               plays by itself after AUTO_PLAY_S seconds.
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
const SPIN_MS = 5200;
const HANDOFF_MS = 2000;         // how long a category that Any landed on stays up
const TURNS = 5;                 // full turns before slowing onto the winner
const LABEL_MAX = 30;            // characters of a game's name on its slice, at most
const MIN_FONT = 16, MAX_FONT = 34;   // px, before the screen's pixel ratio
const SLICE_COLORS = ["#ff5d73", "#5cc8ff", "#ffd23f", "#3ddc97", "#b98bff", "#ff9f43"];
const BUTTON = { a: 0, b: 1, back: 8, start: 9, up: 12, down: 13, left: 14, right: 15 };
const STICK = 0.6;
const REPEAT_FIRST_MS = 380, REPEAT_MS = 130;

const $ = (id) => document.getElementById(id);

let categories = [];    // [{ name, image, games: [{ name, image }] }]
let canPlay = false;
let screen = "categories";
let focus = 0;          // the highlighted category tile (0 = Any)
let pool = [];          // the wheel's games: [{ name, image, category, game }]
let poolName = "";
let angle = 0;          // the wheel's rotation, radians
let spinning = false;
let winner = null;      // index into pool once the wheel stops
let countdown = null;   // { until, timer }
let quitArmed = 0;      // time of the first B on the categories screen
let starting = false;
let fromAny = false;    // picked Any: the first wheel is categories, so each is equally likely
let handoff = null;     // timer from a category's slice to its own wheel

// Data ---------------------------------------------------------------------------

async function loadGames() {
  try {
    const r = await fetch("/api/roulette", { cache: "no-store" });
    const data = await r.json();
    categories = data.categories || [];
    canPlay = !!data.can_play;
  } catch {
    categories = [];
  }
  draw();
}

function tiles() {
  const all = categories.reduce((n, c) => n + c.games.length, 0);
  return [{ name: "Any", count: all, image: null, any: true },
    ...categories.map((c) => ({ name: c.name, count: c.games.length, image: c.image }))];
}

function choose(i) {
  const t = tiles()[i];
  if (!t || !t.count) return;
  fromAny = !!t.any;
  if (fromAny) categoryWheel();
  else gameWheel(i - 1);
  angle = 0;
  screen = "wheel";
  sounds.press();
  draw();
}

// Any spins the categories first, then that category's games: a category with
// more games isn't picked more often.
function categoryWheel() {
  pool = categories.map((c, ci) => ({ name: c.name, image: c.image, pick: ci }));
  poolName = "Any game";
  winner = null;
}

function gameWheel(ci) {
  pool = categories[ci].games.map((g, gi) => ({ ...g, category: ci, game: gi }));
  poolName = categories[ci].name;
  winner = null;
}

function stopHandoff() {
  clearTimeout(handoff);
  handoff = null;
}

// Drawing ------------------------------------------------------------------------

function draw() {
  const main = $("main");
  main.replaceChildren();
  if (screen === "categories") drawCategories(main);
  else drawWheelScreen(main);
}

function drawCategories(main) {
  const list = tiles();
  if (list.length === 1) {
    main.append(h("div", { class: "rl-empty" },
      h("h1", {}, "No challenge games yet"),
      h("p", {}, "Set GM_CHALLENGES to a folder with one subfolder per kind of game.")));
    help("B Quit");
    return;
  }
  focus = Math.min(focus, list.length - 1);
  main.append(
    h("h1", { class: "rl-title" }, "Challenge Roulette"),
    h("p", { class: "rl-sub" }, "Pick what you're fighting over"),
    h("div", { class: "rl-tiles" }, ...list.map((t, i) =>
      h("button", { class: `rl-tile${i === focus ? " focus" : ""}${t.any ? " any" : ""}`, onclick: () => choose(i) },
        // The category's own art names it; tiles without art show the name instead.
        t.image ? h("img", { src: t.image, alt: t.name }) : h("span", { class: "rl-tile-name" }, t.any ? "ANY" : t.name),
        h("span", { class: "rl-tile-count" }, `${t.count} games`)))));
  help(Date.now() - quitArmed < 3000 ? "Press B again to leave" : "A Pick   B Quit");
}

function drawWheelScreen(main) {
  const size = Math.min(window.innerHeight * 0.82, window.innerWidth * 0.5);
  const canvas = h("canvas", { class: "rl-wheel", width: size * devicePixelRatio, height: size * devicePixelRatio });
  canvas.style.width = canvas.style.height = `${size}px`;
  main.append(h("div", { class: "rl-stage" },
    h("div", { class: "rl-side" },
      h("h1", { class: "rl-title small" }, poolName),
      h("p", { class: "rl-sub" }, `${pool.length} ${pool[0]?.pick !== undefined ? "kinds of game" : "games"}`)),
    h("div", { class: "rl-wheel-wrap" }, h("div", { class: "rl-pointer" }), canvas)));
  paintWheel(canvas);
  if (winner !== null && !spinning) main.append(winnerCard(pool[winner]));
  if (spinning || handoff) help("");
  else if (winner !== null) help(canPlay ? "A Play now   B Spin again   Back Categories" : "B Spin again   Back Categories");
  else help("A Spin   B Categories");
}

function paintWheel(canvas) {
  const ctx = canvas.getContext("2d");
  const s = canvas.width, r = s / 2 - 6 * devicePixelRatio;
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
    ctx.fillStyle = SLICE_COLORS[i % SLICE_COLORS.length];
    if (n % SLICE_COLORS.length === 1 && i === n - 1) ctx.fillStyle = SLICE_COLORS[2];   // no two neighbors alike
    ctx.fill();
    ctx.strokeStyle = "rgba(0,0,0,.35)";
    ctx.lineWidth = 2 * devicePixelRatio;
    ctx.stroke();
    ctx.save();
    ctx.rotate(a0 + slice / 2);
    const { label, font } = fitLabel(ctx, i, r, slice);
    ctx.font = font;
    ctx.fillStyle = "#10122a";
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    ctx.fillText(label, r - 16 * devicePixelRatio, 0);
    ctx.restore();
  }
  ctx.restore();
  ctx.beginPath();
  ctx.arc(s / 2, s / 2, r * 0.12, 0, Math.PI * 2);
  ctx.fillStyle = "#161936";
  ctx.fill();
  ctx.lineWidth = 4 * devicePixelRatio;
  ctx.strokeStyle = "#ffd23f";
  ctx.stroke();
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
  return h("div", { class: "rl-winner" },
    h("div", { class: "rl-winner-card" },
      g.image ? h("img", { src: g.image, alt: "" }) : null,
      h("div", { class: "rl-winner-text" },
        h("p", { class: "rl-sub" }, "The wheel says"),
        h("h2", {}, g.name),
        g.mode ? h("p", { class: "rl-mode" }, `Play: ${g.mode}`) : null,
        g.steps?.length ? h("ol", { class: "rl-steps" }, ...g.steps.map((t) => h("li", {}, t))) : null,
        canPlay && countdown ? h("p", { class: "rl-count" }, countdownText()) : null)));
}

function countdownText() {
  const left = Math.max(0, Math.ceil((countdown.until - Date.now()) / 1000));
  return `Starting in ${left}…`;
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
  const canvas = document.querySelector(".rl-wheel");
  const t0 = performance.now();
  let lastSlice = Math.floor((from + slice / 2) / slice);
  const frame = (now) => {
    const p = Math.min(1, (now - t0) / SPIN_MS);
    const ease = 1 - Math.pow(1 - p, 4);
    angle = from + (to - from) * ease;
    paintWheel(canvas);
    const cur = Math.floor((angle + slice / 2) / slice);
    if (cur !== lastSlice) {
      lastSlice = cur;
      sounds.move();
    }
    if (p < 1) return requestAnimationFrame(frame);
    angle = to % (Math.PI * 2);
    spinning = false;
    winner = target;
    sounds.right();
    const pick = pool[target].pick;
    if (pick !== undefined) {
      // A category won: show it for a moment, then spin its games.
      handoff = setTimeout(() => {
        handoff = null;
        gameWheel(pick);
        angle = 0;
        draw();
        spin();
      }, HANDOFF_MS);
    } else if (canPlay) startCountdown();
    draw();
  };
  requestAnimationFrame(frame);
}

function startCountdown() {
  stopCountdown();
  const seconds = pool[winner]?.steps?.length ? AUTO_PLAY_HOWTO_S : AUTO_PLAY_S;
  countdown = { until: Date.now() + seconds * 1000 };
  // Only the number changes: redrawing the whole card would replay its pop-in
  // animation on every tick and make it flash.
  countdown.timer = setInterval(() => {
    if (Date.now() >= countdown.until) return play();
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
  help("");
  toast(`Starting ${g.name}…`, 20000);
  sounds.lockIn();
  try {
    const r = await fetch("/api/roulette/play", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ category: g.category, game: g.game }),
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
  if (screen === "categories") {
    const n = tiles().length;
    const cols = columns();
    if (button === "left") move(-1, n);
    else if (button === "right") move(1, n);
    else if (button === "up") move(-cols, n);
    else if (button === "down") move(Math.min(cols, n - 1 - focus), n);   // onto the last row, even if it's short
    else if (button === "a") choose(focus);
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
  if (handoff) return ["b", "back", "start"].includes(button) ? backToCategories() : undefined;
  if (button === "a") return winner !== null && canPlay ? play() : spinAgain();
  if (button === "b") {
    if (winner !== null) return spinAgain();
    return backToCategories();
  }
  if (button === "back" || button === "start") return backToCategories();
}

// After Any, spinning again starts over from the categories.
function spinAgain() {
  if (fromAny) {
    stopCountdown();
    categoryWheel();
    angle = 0;
    draw();
  }
  spin();
}

function backToCategories() {
  stopCountdown();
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

function move(by, n) {
  const next = focus + by;
  if (next < 0 || next >= n) return;
  focus = next;
  sounds.move();
  draw();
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
