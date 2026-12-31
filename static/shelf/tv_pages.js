// The whole pages on the TV: who's here and their rivals, the split into Red and Blue, the supplies.

import { h } from "/static/shared/live.js";
import { sounds } from "/static/shared/sounds.js";
import { keepingPoints, playoffs, standings } from "/static/shelf/points.js";

/** @typedef {import("/static/shared/types").Shelf} Shelf */

const COLORED_AT = .45;          // how far into its turn a pair gets its colors
const FITS = 24, THINGS_FIT = 40;   // more names, or supplies, than this are drawn smaller

let shown = "";                  // what's on the page now, so it's only drawn again when something changed

/** Forget what was drawn: the page has been closed. */
export const closePage = () => { shown = ""; };

/** Draw the page for this moment. seconds: the server's time. @param {HTMLElement} page  @param {Shelf} shelf */
export function drawPage(page, shelf, seconds) {
  if (shelf.scene === "supplies") return put(page, `supplies ${JSON.stringify([shelf.games, shelf.off, shelf.played])}`, () => supplies(shelf));
  if (!shelf.players.some((p) => p.team)) return put(page, `rivals ${JSON.stringify(shelf.players)}`, () => rivals(shelf));
  const { order = [], start = 0 } = shelf.reveal || {}, turn = (seconds - start) / shelf.pair_seconds;
  if (turn >= order.length) return put(page, `teams ${JSON.stringify([shelf.players, shelf.score, shelf.points])}`, () => teams(shelf));
  const at = Math.max(0, Math.floor(turn)), colored = turn - at >= COLORED_AT;
  put(page, `split ${start} ${at} ${colored}`, () => splitting(shelf, at, colored));
}

function put(page, key, draw) {
  if (key === shown) return;
  shown = key;
  page.replaceChildren(...draw());
}

const scaled = (el, k) => { el.style.setProperty("--k", String(k)); return el; };

function rivals({ players }) {
  const byId = Object.fromEntries(players.map((p) => [p.id, p]));
  const pairs = players.filter((p) => p.rival && p.id < p.rival), alone = players.filter((p) => !p.rival);
  return [h("h2", {}, "Find your rival"),
    h("div", {}, "Who here is about as good as you? Tell whoever has the tablet. You'll be on opposite teams. No rival? You're drawn at random."),
    scaled(h("div", { class: "pairs" },
      ...pairs.map((p) => h("div", {}, p.name, h("i", {}, "  vs.  "), byId[p.rival].name)),
      ...alone.map((p) => h("div", { class: "alone" }, p.name))), Math.min(1.3, Math.sqrt(FITS / Math.max(1, players.length))))];
}

const NAME_SIZE = 6.5, ROOM_FOR_NAMES = 55;   // hundredths of the screen's height
function list(color, names, longest = names.length, rounds = 0) {
  const el = h("div", { class: `side-list ${color}` }, h("h2", {}, `${color === "red" ? "Red" : "Blue"}${rounds ? ` ${rounds}` : ""}`), ...names.map((name) => h("p", {}, name)));
  el.style.setProperty("--name", String(Math.min(NAME_SIZE, ROOM_FOR_NAMES / longest / 1.25)));
  return el;
}
function teams(/** @type {Shelf} */ shelf) {
  const { players, score, points, season_won: champs } = shelf, counting = keepingPoints(shelf);       // only what was written down
  const [red, blue] = ["red", "blue"].map((color) => standings(shelf, players.filter((p) => p.team === color)).map((p) => (counting ? `${p.name} · ${points[p.id]}` : p.name)));
  const longest = Math.max(red.length, blue.length);
  return [h("div", { class: "sides done" }, list("red", red, longest, score.red), list("blue", blue, longest, score.blue)),
    ...(champs ? [h("div", { class: "playoffs" }, `${champs === "red" ? "Red" : "Blue"} won the season. ${playoffs(shelf)}`)] : [])];
}

/** One pair at a time: first the two rivals, then who's Red and who's Blue. */
function splitting({ players, reveal }, at, colored) {
  const byId = Object.fromEntries(players.map((p) => [p.id, p])), before = reveal.order.slice(0, at).flat().map((id) => byId[id]);
  const now = reveal.order[at].map((id) => byId[id]);
  colored ? sounds.reelStop() : sounds.move();
  const person = (p) => h("span", { class: colored ? p.team : "" }, p.name);
  const middle = now.length > 1 ? [person(now[0]), h("i", {}, "vs."), person(now[1])] : [person(now[0])];
  const on = (color) => list(color, before.filter((p) => p.team === color).map((p) => p.name));
  return [h("div", { class: "sides" }, on("red"), h("div", { class: "now" }, ...middle), on("blue"))];
}

/** Everything the games still on the shelf need, each thing once, with the games it's for. */
function supplies({ games, off, played }) {
  const on = games.filter((g) => !off.includes(g.name) && !played.includes(g.name)), things = new Map();
  for (const game of on) for (const thing of game.needs || []) things.set(thing, [...(things.get(thing) || []), game.name]);
  const blank = on.filter((g) => !g.needs).map((g) => g.name);
  return [h("h2", {}, "What tonight's games need"),
    scaled(h("ul", { class: "things" }, ...[...things].map(([thing, names]) => h("li", {}, thing, h("small", {}, names.join(", "))))), Math.min(1, Math.sqrt(THINGS_FIT / Math.max(1, things.size)))),
    ...(blank.length ? [h("div", {}, `Not filled in yet: ${blank.join(", ")}`)] : [])];
}
