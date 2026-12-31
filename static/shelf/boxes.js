// A game as a box: standing on the shelf with its front out, lying in a pile, or in front of
// everyone, as a real box with a lid.

import { h } from "/static/shared/live.js";
import { COVER_COLOR, cover } from "/static/shelf/covers.js";

/** @typedef {import("/static/shared/types").ShelfGame} Game */

const COLORS = ["#7b3f61", "#c96a2b", "#26447d", "#b83a5e", "#5a9bb0", "#33333b", "#6f8f3a", "#a8442f", "#d9a066", "#4b2f6b",
  "#2e7f86", "#d98a2b", "#1f5f74", "#3f6fa3", "#4f8f55", "#7a2f2a", "#e0b83c", "#8c3b74"];
const LIGHT = 150;               // a color brighter than this (of 255) gets dark lettering

/** The same color every time, whatever else is on the shelf. */
function colorOf(name) {
  let sum = 7;
  for (const letter of name) sum = (sum * 31 + letter.codePointAt(0)) % 100003;
  return COVER_COLOR[name] || COLORS[sum % COLORS.length];
}

export function paint(el, name) {
  const color = colorOf(name), [r, g, b] = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16));
  el.style.setProperty("--c", color);
  el.style.setProperty("--on", r * .3 + g * .59 + b * .11 > LIGHT ? "#1c1b22" : "#fbf6ea");
  return el;
}

export const minutes = (seconds) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
export const SIZE_WORDS = { room: "Whole room", "1v1": "1v1", "2v2": "2v2", "3v3": "3v3", finale: "Finale" };

/** The biggest letters at which a name fits the front, in hundredths of the box's width. */
function fitted(name) {
  const WIDE = 68, HIGH = 64;    // the room inside the frame
  for (let size = 37; size > 11; size--) {
    let lines = 1, used = 0;
    for (const word of name.split(" ")) {
      const wide = word.length * size * .43;
      if (wide > WIDE) lines = Infinity;
      if (used && used + wide + size * .2 > WIDE) { lines++; used = 0; }
      used += wide + size * .2;
    }
    if (lines * size <= HIGH) return size;
  }
  return 11;
}

/** @param {Game} game */
function print(game) {
  const el = h("div", { class: "print" }), room = game.who.includes("room") || game.finale;
  const few = !game.finale && game.who.some((w) => w !== "room");
  el.innerHTML = cover(game.name);                    // our own drawings, never anyone's typing
  if (!el.innerHTML) {
    const words = h("div", { class: "words" }, game.name);
    words.style.setProperty("--fit", String(fitted(game.name)));
    el.append(words);
  }
  el.append(h("div", { class: "players" }, few ? "2+" : "All", h("small", {}, !few ? "play" : room ? "or all" : "players")));
  return el;
}

/** @param {Game} game */
export function facing(game) {
  return paint(h("button", { class: "box facing", type: "button", "aria-label": game.name }, print(game)), game.name);
}

/** @param {Game} game */
export function lying(game, place) {
  const el = paint(h("button", { class: "box lying", type: "button" }, game.name), game.name);
  el.style.setProperty("--wide", String(31 + (place * 5) % 4));               // no two quite the same size, or quite straight
  el.style.setProperty("--slide", String(((place * 7) % 5 - 2) * .6));
  return el;
}

const face = (cls, ...inside) => h("div", { class: `f ${cls}` }, ...inside);

/** The box in front: a lid over a tray. @param {Game} game */
export function cube(game) {
  const needs = !game.needs ? h("div", {}, "Not filled in yet") : !game.needs.length ? h("div", {}, "Nothing but people")
    : h("ul", {}, ...game.needs.map((line) => h("li", {}, line)));
  const slip = h("div", { class: "slip" }, game.rule || "Ask whoever added it.", game.seconds ? h("span", { class: "digits" }, minutes(game.seconds)) : null);
  const spine = () => h("span", {}, game.name);
  return paint(h("div", { class: "cube" },
    h("div", { class: "tray" }, face("back"), face("side left"), face("side right"), face("end up"), face("end down"),
      face("floor", slip, h("div", { class: "insert" }, h("small", {}, "What you need"), needs))),
    h("div", { class: "lid" }, face("front", print(game)), face("side left", spine()), face("side right", spine()), face("end up"), face("end down"))), game.name);
}
