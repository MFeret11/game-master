// The reels: drawing them, sliding one by a name, and the spin.

import { h } from "/static/shared/live.js";
import { sounds } from "/static/shared/sounds.js";
import { aHeld } from "/static/roulette/buttons.js";
import { activeReel, machine } from "/static/roulette/state.js";

const ROWS = 5;                  // names showing on a reel; the middle one is in the bar
// A reel is drawn as a drum seen from the front: each name sits this far round
// it from the next (radians), so names away from the bar sit closer together and
// look squashed, as if the strip curves away. The bar's row stays full size.
const CURVE = 0.4;               // 2.5 rows (the window's half height) is then a quarter turn: the drum fills it
const LONG_NAME = { format: 99, category: 15, game: 20 };   // characters: longer names get smaller letters to fit

const SLIDE_MS = 140;            // up/down slides the reel one name
const SPIN_MS = 5000;
const FAST_SPIN = 3;             // holding A while a reel spins runs it this many times faster
const MIN_ROWS = 24;             // names that pass the bar at least, before slowing onto the winner
const LAPS = 3;                  // ...or this many times round a short list, whichever is more
const SLOW_POWER = 1.2;          // how hard the reel brakes: speed falls with time left to this power (higher = longer crawl at the end)
const WIND_UP = 0.12;            // share of the spin spent getting up to speed: a heavy reel starts slowly
const TENSE_AT = 0.5;            // share of the spin after which the reels glow and the heart beats
const HEARTBEAT_MS = 850;

let sliding = null;              // up/down slide: its animation frame
/** @type {WeakMap<Element, Map<number, HTMLElement>>} */
const drawn = new WeakMap();     // a reel's box -> the names on it now, by their place along the strip

// Reel k's rows around its pos, wrapping round like a real reel. This runs on every frame of a
// spin, so a name keeps its element for as long as it's in the window, and only moves.
export function paintReel(k = machine.active) {
  const box = document.querySelector(`.rl-reel[data-reel="${k}"] .rl-reel-rows`);
  const { kind, rows, pos } = machine.reels[k] || {};
  if (!box || !rows?.length) return;
  if (!drawn.has(box)) drawn.set(box, new Map());
  const names = drawn.get(box), gone = new Set(names.keys());
  const middle = Math.floor(ROWS / 2);
  // The curve fits more names in the window than a flat strip, so draw two extra each side.
  const first = Math.floor(pos) - middle - 2;
  for (let at = first; at <= first + ROWS + 3; at++) {
    const off = at - pos;           // rows from the bar: 0 is in it
    const angle = off * CURVE;      // how far round the drum it is from the bar
    if (Math.abs(angle) >= Math.PI / 2) continue;   // round the back, out of sight
    const y = Math.sin(angle) / CURVE, squash = Math.cos(angle);   // in rows
    gone.delete(at);
    if (!names.has(at)) {
      names.set(at, nameOn(kind, rows[((at % rows.length) + rows.length) % rows.length]));
      box.insertBefore(names.get(at), names.get(at + 1) || null);   // in order down the reel
    }
    const el = names.get(at);
    el.style.transform = `translateY(calc(var(--row) * ${y + middle})) scaleY(${squash})`;
    el.style.opacity = String(0.3 + 0.7 * squash);
    el.classList.toggle("in-bar", Math.abs(off) < 0.5);
  }
  for (const at of gone) {
    names.get(at).remove();
    names.delete(at);
  }
}

// One name on a reel. The b carries the payline's diamonds.
const nameOn = (kind, row) => h("div", {
  class: `rl-row ${rowNote(kind, row)} ${row.name.length > LONG_NAME[kind] ? "long" : ""}`, style: fitVars(row.name),
}, h("b", {}, h("span", {}, row.name)));

// Why a reel won't stop on a row, for the styles: a played game, or a category that sits this one out.
function rowNote(kind, row) {
  if (!row.out) return "";
  return kind === "category" ? `skip ${row.done ? "done" : ""}` : "out";
}

// The name's longest word and whole length, in characters, for the styles that
// shrink a name until its longest word fits the reel and the whole name fits two lines.
const fitVars = (name) => `--w: ${Math.max(...name.split(" ").map((word) => word.length))}; --n: ${name.length}`;

// Up/down slides the reel one name, wrapping round.
export function slideReel(by) {
  const reel = activeReel();
  cancelAnimationFrame(sliding);
  const from = reel.pos, to = Math.round(reel.pos) + by, start = performance.now();
  sounds.move();
  const frame = (now) => {
    const p = Math.min(1, (now - start) / SLIDE_MS);
    reel.pos = p < 1 ? from + (to - from) * (1 - (1 - p) * (1 - p)) : to;
    paintReel();
    sliding = p < 1 ? requestAnimationFrame(frame) : null;
  };
  sliding = requestAnimationFrame(frame);
}

// Stop a slide where it is, on the nearest name.
export function stopSlide() {
  cancelAnimationFrame(sliding);
  sliding = null;
  activeReel().pos = Math.round(activeReel().pos);
}

// Spin the reel in use onto row target, then call stopped().
export function spinTo(target, stopped) {
  const reel = activeReel(), count = reel.rows.length, from = reel.pos;
  // Always down the reel, past at least MIN_ROWS names (or LAPS times round).
  let to = Math.floor(from) + Math.max(MIN_ROWS, LAPS * count);
  to += (((target - to) % count) + count) % count;
  sounds.rumble();
  // The spin's own clock: it runs FAST_SPIN times faster while A is held.
  let elapsed = 0, last = performance.now(), nextBeat = 0, lastRow = Math.round(from);
  const frame = (now) => {
    elapsed += (now - last) * (aHeld() ? FAST_SPIN : 1);
    last = now;
    const p = Math.min(1, elapsed / SPIN_MS);
    reel.pos = p < 1 ? from + (to - from) * heavyEase(p) : to;
    paintReel();
    if (Math.round(reel.pos) !== lastRow) {
      lastRow = Math.round(reel.pos);
      sounds.clack();
    }
    document.body.classList.toggle("tense", p >= TENSE_AT && p < 1);
    if (p >= TENSE_AT && now >= nextBeat) {
      sounds.heartbeat();
      nextBeat = now + HEARTBEAT_MS;
    }
    if (p < 1) requestAnimationFrame(frame);
    else stopped();
  };
  requestAnimationFrame(frame);
}

// A heavy reel: speed builds over WIND_UP, then fades away (speed falls with
// the time left to the power SLOW_POWER), so it creeps the last few names.
// Returns how far along the spin is, 0..1, for p = share of SPIN_MS gone.
function heavyEase(p) {
  const s = SLOW_POWER + 1;
  const top = 1 / (WIND_UP / 2 + (1 - WIND_UP) / s);   // top speed that makes the whole spin cover 1
  if (p < WIND_UP) return (top * p * p) / (2 * WIND_UP);
  const q = (p - WIND_UP) / (1 - WIND_UP);             // 0..1 through the slowing part
  return top * (WIND_UP / 2 + ((1 - WIND_UP) * (1 - Math.pow(1 - q, s))) / s);
}
