// The shelf on the TV. The server says what's out, which box is in front and whether it's open;
// this page catches up with it, one move at a time (catchUp). The tablet has the same buttons, and
// so does this screen, for a controller, a keyboard or a mouse: nobody ever needs a phone.

import { ask, dialogOpen } from "/static/shared/ask.js";
import { readControllers, setServerPads } from "/static/shared/controllers.js";
import { dialogPress } from "/static/shared/dialog_pad.js";
import { Live, h } from "/static/shared/live.js";
import { MUSIC, musicAgain, setMusic } from "/static/shared/playlist.js";
import { post } from "/static/shared/post.js";
import { sounds } from "/static/shared/sounds.js";
import { toast } from "/static/shared/toast.js";
import { SIZE_WORDS, cube, facing, lying, minutes } from "/static/shelf/boxes.js";
import { above, board, callOut, hasNames } from "/static/shelf/matches.js";
import { closePage, drawPage } from "/static/shelf/tv_pages.js";

/** @typedef {import("/static/shared/types").Shelf} Shelf */

const $ = (id) => document.getElementById(id);
const wait = (ms) => new Promise((go) => setTimeout(go, ms));
const PUT_BACK_MS = 700;
const LOW_SECONDS = 5;
const LATE_SECONDS = 1.5;                  // a show that started longer ago than this has been missed: just show how it ended
const FRONT = [-8, 24], LOOK_IN = [-14, 8], LYING = [-90, 0], STANDING = [0, 0];   // how the box is turned

/** @type {Shelf} */
let shelf = null;
let ahead = 0;                             // the server's clock, compared to this one (seconds)
let canQuit = false;
const seconds = () => Date.now() / 1000 + ahead;
const gameCalled = (name) => shelf.games.find((g) => g.name === name);

const send = (action, args = {}) => post("/api/shelf", { action, at: shelf.at, ...args })
  .then(async (r) => { if (!r.ok) { const { error, message } = await r.json(); if (error !== "moved_on") toast(message); } })
  .catch(() => {});                        // no server: the next state sorts it out

// The shelves ---------------------------------------------------------------------------

/** @type {Map<string, HTMLElement>} */
const boxes = new Map();                   // the box of every game on the shelf
let built = "";                            // the games the shelves were last built for

const PLANKS_MIN = 3, WIDTH = 166, SPOT = 35;   // a spot holds a box facing out, or a pile
const PILE = 4;                            // boxes in one

/** How many planks, and how many boxes can face out. The rest go in piles. */
function plan(count) {
  for (let planks = PLANKS_MIN; ; planks++) {
    const spots = planks * Math.floor(WIDTH * planks / PLANKS_MIN / SPOT);
    const out = Math.min(count, Math.floor((PILE * spots - count) / (PILE - 1)));
    if (out >= Math.min(count, planks + 1)) return { planks, out };
  }
}

function buildShelves() {
  const games = shelf.games.filter((g) => !shelf.off.includes(g.name)), key = JSON.stringify(games);
  if (key === built) return;
  built = key;
  boxes.clear();
  const { planks, out } = plan(games.length);
  document.documentElement.style.setProperty("--b", `calc(var(--u) * ${PLANKS_MIN / planks})`);
  const drawn = games.filter((g) => facing(g).querySelector("svg")), rest = games.filter((g) => !drawn.includes(g));
  const front = [...drawn, ...rest].slice(0, out), stacked = [...drawn, ...rest].slice(out);
  const spots = front.map((game) => keep(game, facing(game)));
  for (let i = 0; i < stacked.length; i += PILE) {
    // Spread the piles out between the boxes that face out.
    const pile = h("div", { class: "pile" }, ...stacked.slice(i, i + PILE).map((game, n) => keep(game, lying(game, i + n))));
    spots.splice(Math.round((i / PILE + .5) * (front.length / Math.ceil(stacked.length / PILE) + 1)), 0, pile);
  }
  const each = Math.ceil(spots.length / planks);
  $("shelves").replaceChildren(...Array.from({ length: planks }, (_, i) => h("section", { class: "plank" }, ...spots.slice(i * each, (i + 1) * each))));
}
function keep(game, el) {
  el.addEventListener("click", () => send("pick_up", { game: game.name }));
  boxes.set(game.name, el);
  return el;
}

/** A light hops along the shelf and slows down. */
async function hop() {
  const there = [...boxes.values()].filter((el) => !el.classList.contains("gone"));
  let lit = null;
  for (let n = 0; n < 14 && there.length > 1; n++) {
    lit?.classList.remove("lit");
    const others = there.filter((el) => el !== lit);
    lit = others[Math.floor(Math.random() * others.length)];
    lit.classList.add("lit");
    sounds.move();
    await wait(60 + n * n * 1.8);
  }
  lit?.classList.remove("lit");
}

// The games that are out -----------------------------------------------------------------

/** @type {Map<string, HTMLElement>} */
const choices = new Map();
let rowShown = "";

function drawRow() {
  const out = shelf.draw, many = out && out.kind !== "room" && out.kind !== "one", row = $("row");
  const key = many ? `${out.start} ${JSON.stringify(out.games)}` : "";
  row.hidden = !many;
  if (key === rowShown) return;
  const again = rowShown.split(" ")[0] === key.split(" ")[0];      // one was swapped: only the first time do they all land
  rowShown = key;
  choices.clear();
  if (!many) return row.replaceChildren();
  row.classList.toggle("still", again);
  const title = h("h2", {}, out.kind === "finale" ? "Playoffs: pick one" : `Split round: ${out.games.length} ${out.games.length > 1 ? "games" : "game"}`);
  if (hasNames(out)) {
    return row.replaceChildren(title, board(shelf, (name, box) => {
      box.addEventListener("click", () => send("pick_up", { game: name }));
      choices.set(name, box);
      return box;
    }));
  }
  const perLine = out.games.length <= 5 ? out.games.length : Math.ceil(out.games.length / 2);
  const size = Math.min(out.games.length <= 5 ? 40 : 25, 160 / perLine - 5);
  row.replaceChildren(title,
    h("div", { class: "choices", style: `--b: calc(var(--u) * ${size / 22.5}); max-width: calc(${perLine * (size + 5) + 6} * var(--u))` },
      ...out.games.map(({ name, size: players }, i) => {
        const el = facing(gameCalled(name));
        el.addEventListener("click", () => send("pick_up", { game: name }));
        choices.set(name, el);
        return h("div", { class: "choice", style: `animation-delay: ${i * .16}s` }, el, out.kind === "split" ? h("b", {}, SIZE_WORDS[players]) : null);
      })));
}

// The box in front -------------------------------------------------------------------------

let held = null;                           // the name of the game that's in front now
let lidOff = false;

const fly = $("fly");
const aim = (/** @type {number[]} */ [x, y]) => { /** @type {HTMLElement} */ (fly.firstChild).style.transform = `rotateX(${x}deg) rotateY(${y}deg)`; };
const home = (name) => choices.get(name) || boxes.get(name);
const lyingAt = (el) => (el?.classList.contains("lying") ? LYING : STANDING);

/** Where the box stands, as a move from the middle of the screen. */
function from(el) {
  const { x, y, width, height } = el?.getBoundingClientRect() || {}, size = fly.offsetWidth;
  if (!width) return "scale(.1)";          // it has left the shelf
  return `translate3d(${x + width / 2 - (fly.offsetLeft + size / 2)}px, ${y + height / 2 - (fly.offsetTop + size / 2)}px, 0) scale(${width / size})`;
}

function pickUp(name) {
  held = name;
  lidOff = false;
  const el = home(name);
  $("hand").hidden = false;
  fly.replaceChildren(cube(gameCalled(name)));
  fly.classList.add("jump");
  aim(lyingAt(el));
  fly.style.transform = from(el);
  void fly.offsetWidth;                    // draw it there first, so that it moves from there
  fly.classList.remove("jump");
  el?.classList.add("out");
  fly.style.transform = "none";
  aim(FRONT);
  sounds.clack();
}

async function putBack() {
  const el = home(held);
  turnLid(false);
  aim(lyingAt(el));
  fly.style.transform = from(el);
  await wait(PUT_BACK_MS);
  if (!choices.has(held)) boxes.get(held)?.classList.remove("out");
  choices.get(held)?.classList.remove("out");
  $("hand").hidden = true;
  held = null;
  sounds.clack();
}

function turnLid(off) {
  if (lidOff === off) return;
  lidOff = off;
  /** @type {HTMLElement} */ (fly.firstChild).classList.toggle("open", off);
  fly.style.transform = off ? "translate3d(calc(14 * var(--u)), 0, 0)" : "none";
  aim(off ? LOOK_IN : FRONT);
  if (off) sounds.reelStop();
}

let rang = 0;                              // the timer that has already gone off
function tick() {
  if (shelf?.scene === "teams" && !shelf.draw) drawPage($("page"), shelf, seconds());
  const face = fly.querySelector(".digits");
  if (!face || !held) return;
  const left = shelf.clock ? Math.max(0, shelf.clock - seconds()) : null;
  const words = left === null ? minutes(gameCalled(held)?.seconds || 0) : left ? minutes(Math.ceil(left)) : "Time!";
  if (face.textContent !== words) face.textContent = words;
  face.classList.toggle("low", left !== null && left <= LOW_SECONDS);
  if (left === 0 && rang !== shelf.clock) {
    rang = shelf.clock;
    if (seconds() - shelf.clock < LATE_SECONDS) sounds.timeUp();
  }
}

// Catching up with the server ----------------------------------------------------------------

let busy = false, again = false;
let drawShown = 0;                         // the draw whose show is over
let calling = false;                       // the matches are being called out: any button skips to all of them

async function catchUp() {
  if (busy) { again = true; return; }
  busy = true;
  do {
    again = false;
    await oneRound().catch((err) => { console.error(err); });
  } while (again);
  busy = false;
}

async function oneRound() {
  if (shelf.playing) return location.replace(`/${shelf.playing}?shelf=1`);
  const out = shelf.draw;
  if (held && held !== shelf.held) await putBack();
  if (!held) buildShelves();
  for (const [name, el] of boxes) el.classList.toggle("gone", shelf.played.includes(name));
  const page = $("page"), whole = !out && shelf.scene !== "shelf";
  page.hidden = !whole;
  if (whole) drawPage(page, shelf, seconds()); else closePage();
  if (out && out.start !== drawShown) {
    drawShown = out.start;
    if (out.seconds && seconds() - out.start < LATE_SECONDS) {
      $("bar").hidden = $("row").hidden = true;
      document.body.classList.remove("away");
      await hop();
      const stillOut = () => shelf.draw?.start === out.start;
      if (hasNames(out) && stillOut() && shelf.draw.seconds) {
        document.body.classList.add("away", "several");
        calling = true;
        await callOut($("call"), shelf, seconds, () => calling && stillOut() && shelf.draw.seconds > 0);
        calling = false;
      }
      if (!stillOut()) { again = true; return; }                        // taken back meanwhile
    }
  }
  drawRow();
  document.body.classList.toggle("away", Boolean(shelf.draw) || whole);
  document.body.classList.toggle("several", choices.size > 0 && !shelf.held);
  for (const [name, el] of boxes) el.classList.toggle("out", name === held || choices.has(name));
  $("row").style.visibility = shelf.held ? "hidden" : "";
  if (shelf.held && held !== shelf.held) pickUp(shelf.held);
  if (held) turnLid(shelf.lid);
  const match = shelf.held && hasNames(shelf.draw) && shelf.draw.games.find((g) => g.name === shelf.held);
  $("above").hidden = !match;
  if (match) $("above").replaceChildren(above(shelf, match));
  drawBar();
  tick();
}

// The buttons along the bottom ------------------------------------------------------------------

/** What makes sense now: [words, what it does]. The first is where a controller starts; "back" marks the one B presses. */
function buttons() {
  // Without the score first: a stray press shouldn't give anyone a point.
  const played = (words) => [[words, () => send("played")],
    ...(shelf.players.some((p) => p.team) ? [["Red won", () => send("played", { won: "red" })], ["Blue won", () => send("played", { won: "blue" })]] : [])];
  const { draw: out, held: front, scene } = shelf, game = front && gameCalled(front);
  if (front) {
    const several = out.kind === "split" || out.kind === "finale";
    return [
      shelf.clock ? ["Stop the timer", () => send("stop_clock")] : game.seconds && shelf.lid ? [`Start ${minutes(game.seconds)}`, () => send("start_clock")]
        : [shelf.lid ? "Close it" : "Open it", () => send("turn_lid", { on: !shelf.lid })],
      game.opens && ["Play it here", () => send("play")],
      out.kind !== "one" && ["Swap it", () => send("swap", { game: front })],
      ...(out.kind === "split" ? [] : out.kind === "finale" ? [["We played it", () => send("played")]] : played("We played it")),
      [several ? "Back to the games" : "Put it back", () => send("put_back"), "back"],
    ];
  }
  if (out) return [...(out.kind === "split" ? played("We played them all") : []), ["Put them back", () => send("put_back"), "back"]];
  if (scene !== "shelf") {
    return [["To the shelf", () => send("show", { scene: "shelf" }), "back"],
      scene === "teams" && shelf.players.length > 1 && !shelf.players.some((p) => p.team) && ["Split the rivals", () => send("split_teams")]];
  }
  return [["Whole room", () => send("draw_room")], ["Split round", splitRound], ["Playoffs", () => send("draw_finale")],
    ["Teams", () => send("show", { scene: "teams" })], ["Supplies", () => send("show", { scene: "supplies" })]];
}

const SIDES_TO_ASK = [2, 3, 4, 5, 6, 7, 8, 9, 10];
async function splitRound() {
  const judges = await ask("Split round: do some people judge?", [
    { label: "Never mind", value: null }, { label: "Yes, with judges", value: true, kind: "first" }, { label: "No, everyone plays at once", value: false, kind: "first" }]);
  if (judges === null) return;
  const per_side = shelf.players.some((p) => p.team) ? undefined       // the server counts the teams
    : await ask("How many on a side?", [{ label: "Never mind", value: 0 }, ...SIDES_TO_ASK.map((n) => ({ label: String(n), value: n, kind: "first" }))]);
  if (per_side !== 0) send("draw_split", { judges, per_side });
}

let barShown = "";
function drawBar() {
  const now = buttons().filter(Boolean), key = JSON.stringify([shelf.at, now.map(([words]) => words)]);
  $("bar").hidden = false;
  const gone = shelf.played.filter((name) => boxes.has(name)).length;
  $("count").textContent = shelf.problem || (gone ? `${boxes.size - gone} games left, ${gone} played` : `${boxes.size} games`);
  const { red, blue } = shelf.score;
  $("score").hidden = !red && !blue;
  $("score").replaceChildren("Red ", h("b", { class: "red" }, red), h("b", { class: "blue" }, blue), " Blue");
  if (key === barShown) return;
  barShown = key;
  const keepOn = document.activeElement?.closest("#bar")?.contains(document.activeElement) ? document.activeElement.textContent : null;
  $("bar").replaceChildren(...now.map(([words, act, back], i) => h("button", { class: `btn ${i ? "" : "main"}`, type: "button", onclick: act, "data-back": back }, words)));
  const all = [...$("bar").querySelectorAll("button")];
  if (!dialogOpen()) (all.find((b) => b.textContent === keepOn) || all[0])?.focus(/** @type {any} */ ({ focusVisible: moving }));
}

// A controller, or the arrow keys -----------------------------------------------------------------

let moving = false;                        // someone is using one, so show what's picked
const WAYS = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] };

function press(button) {
  if (dialogOpen()) return dialogPress(button);
  if (calling) { calling = false; return; }
  if (!shelf || busy) return;
  const bar = [...$("bar").querySelectorAll("button")];
  if (button === "start") return menu();
  if (button === "b") return bar.find((b) => b.dataset.back)?.click();
  const on = shelf.draw || shelf.scene !== "shelf" ? choices : boxes;
  const all = [...(shelf.held ? [] : [...on.values()].filter((el) => !el.classList.contains("gone"))), ...bar];
  const here = /** @type {HTMLElement} */ (document.activeElement);
  if (button === "a") return all.includes(/** @type {any} */ (here)) ? (sounds.press(), here.click()) : bar[0]?.click();
  const way = WAYS[button];
  if (!way) return;
  moving = true;
  sounds.move();
  (all.includes(/** @type {any} */ (here)) ? nearest(all, here, way) : bar[0])?.focus(/** @type {any} */ ({ focusVisible: true }));
}

/** The closest one that way, or the same one if there's nothing there. */
function nearest(all, here, [right, down]) {
  const middle = (el) => { const r = el.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }, [x, y] = middle(here);
  let best = here, least = Infinity;
  for (const el of all) {
    const [a, b] = middle(el), along = (a - x) * right + (b - y) * down, across = Math.abs((a - x) * down) + Math.abs((b - y) * right);
    if (along > 4 && along + across * 2.5 < least) [best, least] = [el, along + across * 2.5];
  }
  return best;
}

async function menu() {
  const choice = await ask("Menu", [{ label: "Carry on", value: null },
    ...(shelf.undo ? [{ label: `Undo ${shelf.undo}`, value: "undo", kind: "first" }] : []),
    ...(canQuit ? [{ label: "Quit (the evening is saved)", value: "quit", kind: "first" }] : [])]);
  if (choice === "undo") send("undo");
  if (choice === "quit") post("/api/quit").catch(() => {});
}

const KEYS = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down", Escape: "b" };
addEventListener("keydown", (e) => {
  if (!KEYS[e.key] || (dialogOpen() && e.key === "Escape")) return;    // ask.js has its own Escape
  e.preventDefault();
  press(KEYS[e.key]);
});
$("call").addEventListener("click", () => { calling = false; });
readControllers({ press: (_, button) => press(button) });

// ---------------------------------------------------------------------------------------------------

const live = new Live({
  onMessage: (msg) => {
    if (msg.type === "hello") musicAgain(live);
    if (msg.type === "pads") return setServerPads(msg.pads);
    if (msg.type !== "state") return;
    shelf = msg.state.shelf;
    ahead = shelf.now - Date.now() / 1000;
    setMusic(live, MUSIC.full);              // one of our own games may have turned it down
    catchUp();
  },
  onStatus: (status) => $("banner").classList.toggle("show", status === "offline"),
});
live.start();
setInterval(tick, 100);
fetch("/api/info").then((r) => r.json()).then((info) => { canQuit = info.can_quit; }).catch(() => {});
