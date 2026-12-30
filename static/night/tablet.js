// What the tablet's three tabs share: the night as the server last sent it, what's open on
// this screen, sending a tap, and the pieces the tabs are built from.

import { h } from "/static/shared/live.js";
import { post } from "/static/shared/post.js";
import { toast } from "/static/shared/toast.js";

const STEP_PAUSE_MS = 350;       // a double tap must not land on the next step's button

export const MY_ID = "gm-my-id";   // in localStorage: the player whose phone this is (me.js)

export const tablet = {
  /** @type {import("/static/shared/types").Night} */
  night: null,
  /** @type {"now" | "people" | "games"} */
  tab: "now",
  /** @type {{ match: number, player: number } | null} */
  voter: null,             // the judge who tapped their name
  /** @type {number | null} */
  missing: null,           // the match someone is missing from
  /** @type {{ round: number, name: string, winner: string | null, votes: { judge: string, side: string }[] }[] | null} */
  ballots: null,           // who voted for whom, while someone is looking it up
  choosing: false,         // picking the group game by hand
  /** @type {string | null} */
  secret: null,            // the answer, or word to act out, that only this screen shows
};

/** Back to the plain Now tab. */
export function closeAll() {
  tablet.ballots = null;
  tablet.voter = tablet.missing = null;
  tablet.choosing = false;
}

// Drawing again: the page does it (remote.js), the tabs ask for it.
let redraw = () => {};
export const onRedraw = (draw) => { redraw = draw; };

/** Change what's open on this screen, then draw it: open(() => { tablet.missing = 2; }). */
export function open(change) {
  change();
  redraw();
}

// Taps ------------------------------------------------------------------------------------

let busy = false;
let stepAt = -Infinity;

/** The night moved on to another step: buttons wait a moment. */
export const newStep = () => { stepAt = performance.now(); };

// Every tap goes to the server with the step of the night it was made on (at); if the night has
// moved on, it doesn't count, which is also what keeps two people from skipping a step together.
// Things that are fine at any step send at: null. Says whether it worked.
export async function act(action, args = {}) {
  if (busy || performance.now() - stepAt < STEP_PAUSE_MS) return false;
  busy = true;
  try {
    const answer = await post("/api/night", { action, at: tablet.night?.at, ...args });
    if (answer.ok) return true;
    const { error, message } = await answer.json().catch(() => ({}));
    if (error !== "moved_on") toast(message || "That didn't work. Try again.");
    return false;
  } catch {
    toast("Can't reach the TV. Is this on the same Wi-Fi?");
    return false;
  } finally {
    busy = false;
  }
}

// Words -----------------------------------------------------------------------------------

export const name = (player) => tablet.night.players[player].name;
export const names = (players) => players.map(name).join(" & ");
export const list = (players) => players.map(name).join(", ").replace(/, ([^,]*)$/, " and $1");
export const against = (match) => match.sides.map(names).join(" vs ");
export const clock = (seconds) => `${Math.floor(seconds / 60)}:${String(Math.round(seconds) % 60).padStart(2, "0")}`;

// Pieces ----------------------------------------------------------------------------------

export const button = (words, onclick, props = {}) => h("button", { type: "button", onclick, ...props }, words);

/** The big one: what the night needs next. */
export const go = (words, onclick, extra = "") => button(words, onclick, { class: `rm-go ${extra}`, id: "go" });

/** A quieter way on. */
export const alt = (words, onclick) => button(words, onclick, { class: "rm-alt" });

export const head = (title, words) => [h("h1", {}, title), words ? h("p", {}, words) : null];
export const line = (words) => h("p", { class: "rm-line" }, words);

/** Pick one of these: a grid of names, sides or games. */
export const pick = (...buttons) => h("div", { class: "rm-pick" }, ...buttons);
export const small = (...buttons) => h("div", { class: "rm-small" }, ...buttons);
export const stepper = (words, ...buttons) => h("div", { class: "rm-steps" }, h("span", {}, words), ...buttons);

/** One match, with what can be done about it under its name. */
export const matchBox = (match, words, ...rest) =>
  h("div", { class: "rm-match" }, h("strong", {}, match.game.name), h("small", {}, words), ...rest);

export const teamClass = (team) => (team === null ? "" : `team t${team}`);

/** A text box, looked up each time: drawing again makes new ones. */
export const field = (id) => /** @type {HTMLInputElement} */ (document.getElementById(id));
