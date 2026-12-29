// A wave of challenges on the TV: a card per match, filled in bit by bit while it's drawn; and
// the spotlight, when one match has the whole screen.

import { h } from "/static/shared/live.js";
import { clockText } from "/static/night/tv_clock.js";
import { big, bump, foot, plate, title, top, versus, withScores } from "/static/night/tv_pieces.js";
import { list, name, places, secondWave, tv } from "/static/night/tv_state.js";

const LONG_NAME = 16, LONG_RULE = 40, LONG_PROMPT = 14;   // letters: longer ones are set smaller

export const waveName = () => (secondWave().length ? (tv.night.wave ? "Second wave" : "First wave") : "Everybody at once");

export function wave() {
  const { phase, matches } = tv.night;
  const what = {
    games: "What are we playing?", veto: "Anything we hate?", names: "Who's got what?", ready: "Find your people",
    play: `${matches.filter((m) => m.winner !== null).length} of ${matches.length} done`,
  }[phase];
  const clock = phase === "play" ? h("span", { class: "nt-clock", "data-clock": "night" }, clockText("night")) : null;
  return [
    top(`${waveName()} · ${what}`, clock),
    withScores(h("div", { class: "nt-rows", style: rowHeight(matches.length) }, ...matches.map(card))),
    foot(...footWords()),
  ];
}

function footWords() {
  const { phase, vetoed, wave: number } = tv.night;
  if (phase === "veto") {
    return vetoed ? ["Veto used. These are the games."] : ["The room can throw out ", h("b", {}, "one"), " game before the names go up."];
  }
  if (phase === "ready") return ["Everyone in a match hates it? You can re-roll it ", h("b", {}, "once"), "."];
  if (number === 0 && secondWave().length) return ["Up next: ", h("b", {}, secondWave().map(name).join(", "))];
  return ["Last matches, then a break."];
}

const rowHeight = (count) => `--h:${Math.min(24, (76 - 1.5 * (count - 1)) / count)}vh`;

// A match's card: its game on the left, who plays it on the right. During a reveal only what has
// landed is up; from then on, all of it.
function card(match, i) {
  const landed = tv.show?.landed ? tv.show.landed[i] : 2;
  if (!landed) return h("div", { class: "nt-row empty" });
  const gameSpinning = landed === 1 || (tv.respin?.match === i && tv.respin.player === null);
  const sides = match.sides.map((_, s) => side(match, i, s));
  return h("div", { class: "nt-row" },
    gameSpinning ? h("div", { class: "nt-game blank" }, h("b", { "data-tumble": true }, "?")) : gameBox(match.game, i),
    h("div", { class: "nt-who", style: nameSize(match) },
      h("div", { class: "nt-sides" }, ...(match.kind === "free-for-all" ? sides
        : sides.flatMap((el, s) => (s ? [h("em", {}, "vs"), el] : [el])))),
      judges(match)));
}

function gameBox(game, i) {
  const long = `${game.name.length > LONG_NAME ? "long-name" : ""} ${game.rule.length > LONG_RULE ? "long-rule" : ""}`;
  const where = [game.bag && `Bag ${game.bag}`, game.place].filter(Boolean).join(" · ");
  return h("div", { class: `nt-game ${long} ${bump(`g${i}`)}` },
    h("b", {}, game.name), h("span", {}, game.rule), where ? h("i", {}, where) : null);
}

// One side's players, a place each.
function side(match, i, s) {
  const { phase } = tv.night, order = places(match);
  const filled = tv.show?.filled ? tv.show.filled[i] : ["games", "veto"].includes(phase) ? 0 : Infinity;
  const result = match.winner === null ? "" : match.winner === s ? "won" : "lost";
  return h("div", { class: `nt-side ${result}` }, ...match.sides[s].map((player, k) => {
    const at = order.findIndex(([a, b]) => a === s && b === k);
    const tumbling = (tv.respin?.match === i && tv.respin.player === player) || tv.show?.now === `${i}-${at}`;
    if (tumbling || at >= filled) return h("div", { class: "nt-slot", "data-tumble": tumbling }, "");
    return h("div", { class: `nt-slot in ${bump(`${i}-${at}`)}` }, name(player));
  }));
}

function judges(match) {
  if (!["ready", "play"].includes(tv.night.phase) || !match.judges.length) return null;
  return h("div", { class: "nt-judges" }, ...(match.winner === null ? ["Judges: ", h("b", {}, list(match.judges))] : ["The judges have voted"]));
}

// How big a card's names can be. Partners are stacked, so the height depends on the biggest
// side; the width on how many sides there are and the longest name.
const NAMES_VW = 45, VS_VW = 4, GAP_VW = .8, LETTER = .47;    // a wide capital, as a share of its size
const SLOT_TALL = [.5, .35, .22];                             // a place's share of the card's height, for sides of 1, 2 and 3
function nameSize(match) {
  const count = match.sides.length, tall = SLOT_TALL[match.sides[0].length - 1];
  const longest = Math.max(...match.sides.flat().map((player) => name(player).length), 4);
  const each = (NAMES_VW - (count - 1) * (match.kind === "free-for-all" ? GAP_VW : VS_VW)) / count;
  return `--sh:calc(var(--h)*${tall});--s:min(calc(var(--h)*${tall * .74}),8vh,${(each / (longest * LETTER)).toFixed(2)}vw)`;
}

export function spotlight() {
  const { spot, matches } = tv.night, match = matches[spot.match], words = spot.show || match.game.rule;
  const under = match.judges.length ? ["Judges: ", h("b", {}, list(match.judges))] : spot.show ? [match.game.rule] : [];
  return [
    top(match.game.name),
    big(title(words, words.length > LONG_PROMPT ? "long" : ""),
      versus(match.sides.map((players) => plate(players.map(name).join(" & "))), match.kind === "free-for-all" ? "" : "vs"),
      spot.seconds ? h("div", { class: "nt-timer", "data-clock": "spot" }, clockText("spot")) : null),
    foot(...under),
  ];
}
