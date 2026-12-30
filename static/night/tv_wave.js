// A round of challenges on the TV. The whole round is up at once, one half beside the other, so
// everyone can see what they play and what they judge. Its cards fill in bit by bit while it's
// drawn. Once it's on, the half that's playing gets most of the screen. Also the spotlight, when
// one match has all of it.

import { h } from "/static/shared/live.js";
import { clockText } from "/static/night/tv_clock.js";
import { bump, fit, foot, plate, sign, top } from "/static/night/tv_pieces.js";
import { allVoted, half, list, name, places, team, tv, twoHalves, votesIn } from "/static/night/tv_state.js";

const FREE_FOR_ALL = "free-for-all";

// How big a card is. Everything on it is a multiple of one unit, --u, picked so that a half's cards
// fill the column. These are the heights of its parts, in units (.nt-card in night.css).
const TITLE = 1.4, RULE = .8, LINE = 1.2, JUDGES = 1, PADDING = .65, GAP = .5;
const COLUMN_VH = 71, UNIT_MOST_VH = 5.4;
const LETTER = .5;               // a wide capital's width, as a share of its size
const WIDE = 92, EVEN = 45.5, MAIN = 58, SIDE = 33.5;     // widths of a column of cards, in vw

export function wave() {
  const { phase, matches, wave: now } = tv.night;
  const on = half(now), started = phase === "play" || now === 1;
  const what = {
    games: "What are we playing?", veto: "Anything we hate?", names: "Who's got what?",
    ready: now ? "Trade places!" : "Find your people", play: `${on.filter((m) => m.winner !== null).length} of ${on.length} done`,
  }[phase];
  const clock = phase === "play" ? h("span", { class: "nt-clock", "data-clock": "night" }, clockText("night")) : null;
  const columns = !twoHalves() ? [column("Everybody at once", matches, WIDE)]
    : started ? [column(now ? "Second half" : "First half", on, MAIN), column(now ? "How the first half went" : "Then you trade places", half(1 - now), SIDE, true)]
      : [column("First half", half(0), EVEN), column("Second half", half(1), EVEN)];
  return [
    top(started && twoHalves() ? `${now ? "Second" : "First"} half · ${what}` : `Challenges · ${what}`, clock),
    h("section", { class: `nt-round-card ${started && twoHalves() ? "started" : ""}` }, ...columns),
    foot(...footWords()),
  ];
}

function footWords() {
  const { phase, vetoed, wave: now } = tv.night;
  if (phase === "games") return ["The whole round. Everybody plays one."];
  if (phase === "veto") {
    return vetoed ? ["Veto used. These are the games."] : ["The room can throw out ", h("b", {}, "one"), " game before the names go up."];
  }
  if (phase === "names") return twoHalves() ? ["You play in one half, and judge in the other."] : [""];
  if (phase === "ready") return ["Everyone in a match hates it? You can re-roll it ", h("b", {}, "once"), "."];
  return [now === 0 && twoHalves() ? "When these are done, players and judges trade places." : "Last matches, then a break."];
}

// A half's cards, with a heading. aside: the half that isn't on, smaller and without the rules.
function column(heading, matches, width, aside = false) {
  const tall = (ms) => ms.reduce((sum, m) => sum + TITLE + (aside ? 0 : RULE) + LINE * lines(m) + JUDGES + PADDING, GAP * (ms.length - 1));
  // Side by side, both halves get the same size.
  const most = width === EVEN ? Math.max(tall(half(0)), tall(half(1))) : tall(matches);
  const unit = Math.min(UNIT_MOST_VH, COLUMN_VH / most);
  return h("div", { class: `nt-column ${aside ? "aside" : ""}`, style: `--u:${unit.toFixed(2)}vh;--w:${width}vw` },
    h("h2", {}, heading), h("div", { class: "nt-cards" }, ...matches.map((m) => card(m, tv.night.matches.indexOf(m), width, aside))));
}

// A free-for-all's players go in rows: three across, but four make a square.
const across = (match) => (match.kind === FREE_FOR_ALL && match.sides.length === 4 ? 2 : Math.min(3, match.sides.length));
const lines = (match) => (match.kind === FREE_FOR_ALL ? Math.ceil(match.sides.length / across(match)) : match.sides[0].length);

// A match: its game, who plays it, who judges. During a reveal only what has landed is up; from
// then on, all of it.
function card(match, i, width, aside) {
  const landed = tv.show?.landed ? tv.show.landed[i] : 2, { game } = match;
  const spinning = landed === 1 || (tv.respin?.match === i && tv.respin.player === null);
  const sides = match.sides.map((_, s) => side(match, i, s));
  const where = [game.bag && `Bag ${game.bag}`, game.place].filter(Boolean).join(" · ");
  const ffa = match.kind === FREE_FOR_ALL;
  return h("div", { class: `nt-card ${landed ? "" : "empty"} ${match.winner !== null ? "over" : ""} ${bump(`g${i}`)}`, style: `--lines:${lines(match)}` },
    h("header", {},
      spinning || !landed ? h("b", { "data-tumble": spinning }, landed ? "?" : "") : h("b", {}, game.name),
      landed ? h("i", {}, where && !aside && !spinning ? where : ffa ? "all vs all" : match.kind) : null),
    aside ? null : h("p", {}, spinning || !landed ? "" : game.rule),
    h("div", { class: `nt-sides ${ffa ? "ffa" : ""}`, style: nameSize(match, width) }, ...(ffa ? sides : sides.flatMap((el, s) => (s ? [h("em", {}, "vs"), el] : [el])))),
    judges(match, i, width));
}

// One side's players, a place each, in their team's color.
function side(match, i, s) {
  const order = places(match);
  const filled = tv.show?.filled ? tv.show.filled[i] : ["games", "veto"].includes(tv.night.phase) ? 0 : Infinity;
  const result = match.winner === null ? "" : match.winner === s ? "won" : "lost";
  return h("div", { class: `nt-side ${result}` }, ...match.sides[s].map((player, k) => {
    const at = order.findIndex(([a, b]) => a === s && b === k);
    const tumbling = (tv.respin?.match === i && tv.respin.player === player) || tv.show?.now === `${i}-${at}`;
    if (tumbling || at >= filled) return h("div", { class: "nt-slot", "data-tumble": tumbling }, "");
    return h("div", { class: `nt-slot in t${team(player)} ${bump(`${i}-${at}`)}` }, name(player));
  }));
}

function judges(match, i, width) {
  const { phase } = tv.night, up = tv.show?.judged ? tv.show.judged > i : ["ready", "play"].includes(phase);
  const words = match.judges.length ? list(match.judges) : "the whole room";
  const votes = votesIn(match), label = votes || (match.judges.length > 1 ? "Judges" : "Judge");
  const widest = ((width - 4) / ((words.length + label.length + 3) * LETTER)).toFixed(2);
  return h("div", { class: `nt-judges ${allVoted(match) ? "all-in" : ""} ${bump(`j${i}`)}`, style: `--j:${widest}vw` }, ...(up ? [h("em", {}, label), h("span", {}, words)] : []));
}

// How big a card's names can be: the longest has to fit its place.
const VS_VW = 3.2, PLACE_PADDING_VW = 1;
function nameSize(match, width) {
  const ffa = match.kind === FREE_FOR_ALL, count = across(match);
  const longest = Math.max(...match.sides.flat().map((player) => name(player).length), 5);
  const each = (width - 2 - (count - 1) * (ffa ? .6 : VS_VW)) / count - PLACE_PADDING_VW;
  return `--across:${count};--s:${(each / (longest * LETTER)).toFixed(2)}vw`;
}

// One match has the whole TV: a sign with what they have to do, and the players under it.
export function spotlight() {
  const { spot, matches } = tv.night, match = matches[spot.match], ffa = match.kind === FREE_FOR_ALL;
  const names = match.sides.flat().map(name), rows = Math.max(...match.sides.map((side) => side.length));
  const across = ffa ? names.length : match.sides.length;
  const size = Math.min(26 / rows, ...names.map((words) => fit([words], (92 - 5 * (across - 1)) / across - 3, 99, { most: 11, gap: .5 })));
  const sides = match.sides.map((side) => h("div", {}, ...side.map((player) => plate(name(player), team(player)))));
  const counting = allVoted(match), votes = votesIn(match);
  return [
    top(match.game.name, spot.seconds ? h("span", { class: "nt-clock spot", "data-clock": "spot" }, clockText("spot")) : null),
    h("section", { class: "nt-big nt-spot", style: `--n:${size.toFixed(2)}vh` },
      counting ? sign("All votes are in", { over: match.game.name, wide: 82, most: 22, extra: "wide" }) : sign(spot.show || match.game.rule, { over: spot.show ? match.game.name : "", under: spot.show ? match.game.rule : "", tag: ffa ? "all vs all" : match.kind, wide: 82, most: 22, extra: "wide" }),
      h("div", { class: "nt-facing" }, ...sides.flatMap((el, i) => (i && !ffa ? [h("em", {}, "vs"), el] : [el])))),
    foot(...(match.judges.length ? [votes ? `${votes}. Judges: ` : match.judges.length > 1 ? "Judges: " : "Judge: ", h("b", {}, list(match.judges))] : ["The whole room judges this one."])),
  ];
}
