// Two things held down on purpose, each with a popup that says so:
//   A on a card with too few controllers on. The popup counts them as they come on and starts
//     the game once they all are. B closes it; holding A starts the game regardless.
//   Select, to start fresh: every played game comes back. A countdown shows while it's held,
//     so it can't happen by accident.
//
// The controllers popup sits over the card, on the page's body: drawing the machine again would
// replay the card's entrance.

import { controllerCount } from "/static/shared/controllers.js";
import { h } from "/static/shared/live.js";
import { aHeld } from "/static/roulette/buttons.js";
import { padsNeeded, padsReady } from "/static/roulette/countdown.js";
import { formatOf } from "/static/roulette/rules.js";
import { machine } from "/static/roulette/state.js";

const ANYWAY_HOLD_MS = 2000;    // A held this long starts the game with too few on
const PADS_READY_MS = 1500;     // the popup shows that everyone is on this long, then the game starts
const FRESH_HOLD_MS = 5000;     // Select held this long starts fresh

const plural = (n) => (n === 1 ? "" : "s");

// Too few controllers ---------------------------------------------------------------------

/** @type {{ heldSince: number | null, readySince: number | null } | null} A held to start anyway; enough are on */
let padCheck = null;

export const padCheckOpen = () => padCheck !== null;

export function openPadCheck() {
  padCheck = { heldSince: null, readySince: null };
  drawPadCheck();
}

export function closePadCheck() {
  padCheck = null;
  document.querySelector(".rl-pad-check")?.remove();
}

export function holdAnyway() {
  padCheck.heldSince = performance.now();
}

export function drawPadCheck() {
  if (!padCheck) return;
  document.querySelector(".rl-pad-check")?.remove();
  const on = controllerCount(), need = padsNeeded(), missing = need - on;
  document.body.append(h("div", { class: "ask rl-pad-check" }, h("div", { class: "ask-box" },
    h("p", { class: "ask-question" }, missing > 0 ? `Turn on ${missing} more controller${plural(missing)}` : "All controllers are on"),
    h("div", { class: "rl-pad-lights" }, ...Array.from({ length: need }, (_, i) =>
      h("span", { class: i < on ? "on" : "" }, String(i + 1)))),
    h("p", { class: "rl-sub" }, missing > 0
      ? `${formatOf(machine.format).name} needs ${need}, and ${on === 1 ? "1 is" : `${on} are`} on. Press the center button on each one that's off.`
      : "Starting the game…"),
    h("p", { class: "rl-pad-keys" }, missing > 0 ? h("span", { class: "rl-pad-anyway" }, "Hold A to start anyway") : null,
      h("span", {}, "B Go back")))));
}

// Each frame: true once enough controllers have been on for a moment, or A has been held long enough.
export function padCheckDone(now) {
  if (!padCheck) return false;
  if (padsReady()) padCheck.readySince ??= now;
  else padCheck.readySince = null;
  if (!aHeld()) padCheck.heldSince = null;
  const { heldSince, readySince } = padCheck;
  const share = heldSince === null ? 0 : Math.min(1, (now - heldSince) / ANYWAY_HOLD_MS);
  /** @type {HTMLElement} */ (document.querySelector(".rl-pad-anyway"))?.style.setProperty("--held", String(share));
  return share === 1 || (readySince !== null && now - readySince >= PADS_READY_MS);
}

// Start fresh -------------------------------------------------------------------------------

/** @type {{ source: string, since: number } | null} Select being held, and on what */
let fresh = null;

export const holdingFresh = () => fresh !== null;

export function holdFresh(source) {
  fresh = { source, since: performance.now() };
}

// Select was let go: true if that was the one being held.
export function letGoOfFresh(source) {
  if (fresh?.source !== source) return false;
  fresh = null;
  return true;
}

const freshLeft = () => Math.max(0, FRESH_HOLD_MS - (performance.now() - fresh.since));
const freshText = () => `${Math.ceil(freshLeft() / 1000)}…`;

// Each frame: true once it has been held long enough.
export function freshDone() {
  if (!fresh) return false;
  if (freshLeft() <= 0) {
    fresh = null;
    return true;
  }
  const count = document.querySelector(".rl-fresh-count");
  if (count) count.textContent = freshText();
  return false;
}

// Part of the machine's drawing: a faint note in the corner, and the countdown while it's held.
export function freshNote() {
  return [h("p", { class: "rl-fresh-hint" }, `Hold Select ${FRESH_HOLD_MS / 1000} s to start fresh`),
    fresh ? h("div", { class: "ask" }, h("div", { class: "ask-box" },
      h("p", { class: "ask-question" }, "Keep holding Select to start fresh"),
      h("p", { class: "rl-count rl-fresh-count" }, freshText()),
      h("p", { class: "rl-sub" }, "Every game already played comes back to the machine. Let go to cancel."))) : null].filter(Boolean);
}
