// The pieces the TV's screens are built from (night.css, .nt-).

import { h, nameSize } from "/static/shared/live.js";
import { tv } from "/static/night/tv_state.js";

const LONG_TITLE = 9;            // letters: a longer one is set smaller

export const top = (what, right = null) => h("header", { class: "nt-top" },
  h("span", { class: "nt-mark" }, "GAMEMASTER"),
  tv.night.round ? h("span", { class: "nt-round" }, `Round ${tv.night.round} of ${tv.night.rounds}`) : null,
  h("span", { class: "nt-what" }, what),
  right);
export const foot = (...words) => h("footer", { class: "nt-foot" }, ...words);

/** A big message in the middle. */
export const big = (...children) => h("section", { class: "nt-big" }, ...children);
export const title = (words, extra = "") => h("h1", { class: `${words.length > LONG_TITLE ? "long" : ""} ${extra}` }, words);

/** "landed" on whatever landed a moment ago, so only that bumps. */
export const bump = (key) => (tv.just === key ? "landed" : "");

// Sizes ---------------------------------------------------------------------------------

const LETTER = .44;              // a capital's width in the tall sign letters (--label), as a share of its size
const SMALLEST_VH = 1.8;

/** The biggest size, in vh, at which these names fit a box when they run on from line to line.
 * most: no bigger than this. gap: letters of space around each name. line: a line's height. */
export function fit(names, wideVw, tallVh, { most = 9, gap = 1.5, line = 1.2 } = {}) {
  const wide = wideVw * innerWidth / innerHeight;          // the box's width in vh
  for (let size = most; size > SMALLEST_VH; size -= .2) {
    let lines = 1, used = 0;
    for (const words of names) {
      const width = (words.length + gap) * LETTER * size;
      if (used && used + width > wide) { lines++; used = 0; }
      used += width;
      if (used > wide) lines = Infinity;                   // one name alone is too wide
    }
    if (lines * line * size <= tallVh) return size;
  }
  return SMALLEST_VH;
}
const sized = (size) => `font-size:${size.toFixed(2)}vh`;

// Signs and panels -------------------------------------------------------------------------

const longest = (names) => names.reduce((long, name) => (name.length > long.length ? name : long), "");

/** A painted sign: what's on, in big letters. tag: a small word in its corner. tumbling: the
 * words that will run through it, so there's room for all of them. */
export const sign = (words, { over = "", under = "", tag = "", tumbling = null, extra = "", wide = 68, most = 17 } = {}) =>
  h("div", { class: `nt-sign ${extra}` },
    over ? h("small", {}, over) : null,
    h("h1", { "data-tumble": Boolean(tumbling), style: sized(fit([longest(tumbling || [words])], wide, 99, { most })) }, words),
    under ? h("p", {}, under) : null,
    tag ? h("i", {}, tag) : null);

const IN_A_ROW = 4, CROWD_VH = 24;      // the names of a crowd share this much height

/** Big panels side by side, in their teams' colors: teams, captains, finalists.
 * Each is { words, team, names, under, extra, tumbling, room }. all: the width they share, in vw. */
export function panels(items, { all = 94, tall = 26, most = 11, word = "" } = {}) {
  const crowd = items.length > IN_A_ROW;                   // ties for the final: in rows, without the "vs"
  const across = crowd ? Math.min(IN_A_ROW, Math.ceil(items.length / 2)) : items.length;
  const between = word && !crowd ? 5 : 1.6, each = (all - (across - 1) * between) / across - 3;
  if (crowd) most = Math.min(most, CROWD_VH / Math.ceil(items.length / across));
  // A team's name can be a whole sentence; it wraps (nameSize in live.js). A person's fits on a line.
  const long = items.some((item) => item.words.length > 16);
  const size = long ? null : Math.min(...items.map((item) => fit([item.room || item.words], each, 99, { most, gap: .5 })));
  const listed = Math.min(...items.map((item) => (item.names?.length ? fit(item.names, each, tall, { most: 5.6 }) : 99)));
  const panel = (item) => h("div", { class: `nt-panel ${item.team === null || item.team === undefined ? "" : `team t${item.team}`} ${item.extra || ""}` },
    h("b", { class: long ? `wrap${nameSize(item.words)}` : "", style: size ? sized(size) : "", "data-tumble": item.tumbling }, item.words),
    item.names?.length ? h("div", { style: sized(listed) }, ...item.names.map((name) => h("span", {}, name))) : null,
    item.under ? h("small", {}, item.under) : null);
  return h("div", { class: `nt-panels ${crowd ? "crowd" : ""}`, style: `--across:${across}` }, ...items.flatMap((item, i) => (i && word && !crowd ? [h("em", {}, word), panel(item)] : [panel(item)])));
}
/** A panel still to be filled. The tumbling one is where the names run through (tv_show.js). */
export const blank = (tumbling) => ({ words: "?", room: longest(tv.night.players.map((p) => p.name)), extra: "blank", tumbling });

/** The night so far: every round, with the one that's on (or next) lit. */
export const strip = (lit) => h("div", { class: "nt-strip" }, ...tv.night.plan.map((group, i) =>
  h("span", { class: `${group ? "group" : ""} ${i + 1 < lit ? "over" : i + 1 === lit ? "lit" : ""}` },
    h("b", {}, String(i + 1)), i + 1 === lit ? (group ? "Group game" : "Challenges") : "")));

/** Someone's name on a small plate, in their team's color. */
export const plate = (words, team = null, extra = "") =>
  h("span", { class: `nt-plate ${team === null ? "" : `team t${team}`} ${extra}` }, words);

function scores() {
  if (tv.night.scores_hidden) return h("aside", { class: "nt-scores" }, h("h3", {}, "Scores"), h("p", {}, "Hidden until the final."));
  const order = tv.night.players.map((p, i) => ({ ...p, i })).sort((a, b) => b.points - a.points || a.i - b.i);
  return h("aside", { class: "nt-scores", style: `--n:${Math.max(14, order.length)}` }, h("h3", {}, "Scores"),
    ...order.map((p) => h("p", { class: `t${p.team} ${p.out || p.home ? "off" : ""}` }, h("span", {}, p.name), String(p.points))));
}
export const withScores = (main) => h("section", { class: "nt-body-grid" }, main, scores());
