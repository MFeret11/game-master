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

/** A name on a plate, in its team's color if it has one. */
export const plate = (words, team = null, extra = "") =>
  h("span", { class: `nt-plate ${team === null ? "" : `team t${team}`} ${extra}${nameSize(words)}` }, words);
/** A plate still to be filled. The tumbling one is where the names run through (tv_show.js). */
export const blank = (tumbling) => h("span", { class: "nt-plate blank", "data-tumble": tumbling }, "?");
export const versus = (plates, word = "vs") => h("div", { class: `nt-vs ${plates.length > 3 ? "many" : ""}` },
  ...plates.flatMap((p, i) => (i && word ? [word, p] : [p])));

function scores() {
  if (tv.night.scores_hidden) return h("aside", { class: "nt-scores" }, h("h3", {}, "Scores"), h("p", {}, "Hidden until the final."));
  const order = tv.night.players.map((p, i) => ({ ...p, i })).sort((a, b) => b.points - a.points || a.i - b.i);
  return h("aside", { class: "nt-scores", style: `--n:${Math.max(18, order.length)}` }, h("h3", {}, "Scores"),
    ...order.map((p) => h("p", { class: `t${p.team} ${p.out || p.home ? "off" : ""}` }, h("span", {}, p.name), String(p.points))));
}
export const withScores = (main) => h("section", { class: "nt-body-grid" }, main, scores());
