// Who plays whom in a split round: called one match at a time, then all of them on a board.

import { h } from "/static/shared/live.js";
import { sounds } from "/static/shared/sounds.js";
import { facing, lying } from "/static/shelf/boxes.js";

/** @typedef {import("/static/shared/types").Shelf} Shelf */
/** @typedef {import("/static/shared/types").ShelfOut} Match */

const GAME_AT = .45;                       // how far into its turn a match gets its game
const ONE_COLUMN = 3;                      // more matches than this go in two
// Sizes, in hundredths of the screen's height.
const WIDE = { 1: 150, 2: 84 }, HIGH = 66; // the room for one match, and for all of them
const SPINE_WIDE = 34, SPINE_HIGH = 5.5, GAP = 3.2, SPINE_MOST = { 1: 1.5, 2: 1 };
const NAME_MOST = { 1: 6, 2: 4.6 }, LINE = 1.45;       // LINE: a name's height with the space around it, in letters' size
const ABOVE_WIDE = 150, ABOVE_MOST = 3.6;
/** How wide a name is, compared to the size of its letters. */
const wide = (name) => name.length * .66 + 1.1;

/** Do the people in this draw have names? Not without teams: then the room decides who plays what. */
export const hasNames = (draw) => Boolean(draw?.games.some((g) => g.red.length || g.blue.length));

const names = (/** @type {Shelf} */ shelf, ids) => ids.map((id) => shelf.players.find((p) => p.id === id)?.name).filter(Boolean);
/** "Sam & Alex" @param {Shelf} shelf  @param {string[]} ids */
export const people = (shelf, ids) => names(shelf, ids).join(" & ") || "anyone";

/** fits: how wide a name may be, in letters' sizes; a longer one is written smaller.
    @param {Shelf} shelf  @param {Match} match  @param {HTMLElement | null} middle */
function facingOff(shelf, match, middle, fits = Infinity) {
  const side = (color) => h("div", { class: `team ${color} ${match.won && match.won !== color ? "lost" : ""}` }, ...(names(shelf, match[color]).map((name) => h("span", { style: `font-size: ${Math.min(1, fits / wide(name))}em` }, name))));
  return [side("red"), middle || h("i", {}, "vs."), side("blue")];
}

/** "Sam leads 2–1", for two who have played each other before, if anyone wrote it down. @param {Shelf} shelf  @param {Match} match */
export function record(shelf, match) {
  if (match.red.length !== 1 || match.blue.length !== 1) return "";
  const [one, other] = [match.red[0], match.blue[0]];
  const beat = (a, b) => shelf.wins.filter((win) => win.winners.includes(a) && win.losers.includes(b)).length;
  const [ours, theirs] = [beat(one, other), beat(other, one)];
  if (!ours && !theirs) return "";
  return ours === theirs ? `All square, ${ours}–${theirs}` : `${names(shelf, [ours > theirs ? one : other])[0]} leads ${Math.max(ours, theirs)}–${Math.min(ours, theirs)}`;
}

/** The line above the box in front. @param {Shelf} shelf  @param {Match} match */
export function above(shelf, match) {
  const all = names(shelf, [...match.red, ...match.blue]).reduce((sum, name) => sum + wide(name), 0);
  const el = h("div", { class: "facing-off" }, ...facingOff(shelf, match, null));
  el.style.setProperty("--name", String(Math.min(ABOVE_MOST, ABOVE_WIDE / all)));
  return el;
}

/** Every match, with its game as a box between the two sides. boxOf: keeps each box, by the game's name.
    @param {Shelf} shelf  @param {(name: string, box: HTMLElement) => HTMLElement} boxOf */
export function board(shelf, boxOf) {
  const { games } = shelf.draw, columns = games.length > ONE_COLUMN ? 2 : 1;
  const spine = SPINE_MOST[columns], side = (WIDE[columns] - SPINE_WIDE * spine) / 2 - GAP;
  const name = NAME_MOST[columns];
  let high = 0;
  for (let i = 0; i < games.length; i += columns) {
    const most = Math.max(...games.slice(i, i + columns).flatMap((g) => [g.red.length, g.blue.length]));
    high += Math.max(SPINE_HIGH * spine, most * name * LINE) + GAP;
  }
  const shrink = Math.min(1, HIGH / high);
  const el = h("div", { class: "board" }, ...games.map((match, i) => {
    const box = boxOf(match.name, lying(shelf.games.find((g) => g.name === match.name), i));
    box.style.setProperty("--slide", "0");
    return h("div", { class: "match" }, ...facingOff(shelf, match, box, side / name));
  }));
  for (const [key, value] of Object.entries({ "--spine": spine * shrink, "--name": name * shrink, "--gap": GAP * shrink, "--match": WIDE[columns] })) {
    el.style.setProperty(key, String(value));
  }
  return el;
}

/** Call them out, in time with the server's clock. Stops early once going() says no.
    @param {HTMLElement} page  @param {Shelf} shelf  @param {() => number} seconds  @param {() => boolean} going */
export async function callOut(page, shelf, seconds, going) {
  const { games, start, seconds: lasts } = shelf.draw, first = start + lasts - games.length * shelf.call_seconds;
  const until = async (time) => { while (going() && seconds() < time) await new Promise((go) => setTimeout(go, 50)); };
  for (const [i, match] of games.entries()) {
    await until(first + i * shelf.call_seconds);
    if (!going()) break;
    page.hidden = false;
    const box = facing(shelf.games.find((g) => g.name === match.name));
    box.style.visibility = "hidden";
    const before = record(shelf, match);
    page.replaceChildren(...facingOff(shelf, match, box), ...(before ? [h("p", {}, before)] : []));
    sounds.move();
    await until(first + (i + GAME_AT) * shelf.call_seconds);
    if (!going()) break;
    box.style.visibility = "";
    box.classList.add("lands");
    sounds.reelStop();
  }
  if (going()) await until(start + lasts);
  page.hidden = true;
  page.replaceChildren();
}
