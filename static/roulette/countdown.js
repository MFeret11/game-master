// The winner card's countdown: with no press, the game starts by itself. Most emulators only see
// controllers that were awake when the game started, so it stands still until enough are on.

import { controllerCount } from "/static/shared/controllers.js";
import { formatOf } from "/static/roulette/rules.js";
import { machine, versions } from "/static/roulette/state.js";

const AUTO_PLAY_S = 10;
const AUTO_PLAY_SERIES_S = 20;   // longer for a series, to choose which game
const TICK_MS = 250;

/** @type {{ left: number, last: number, timer: number } | null} left in ms; last: the time of the last tick */
let countdown = null;

export const padsNeeded = () => formatOf(machine.format).pads;
export const padsReady = () => controllerCount() >= padsNeeded();

// Start it, or start it over. timeUp() is called at zero.
export function startCountdown(timeUp) {
  stopCountdown();
  if (!machine.canPlay) return;
  const seconds = versions().length > 1 ? AUTO_PLAY_SERIES_S : AUTO_PLAY_S;
  countdown = { left: seconds * 1000, last: Date.now(), timer: setInterval(() => {
    const now = Date.now();
    if (padsReady()) countdown.left -= now - countdown.last;
    countdown.last = now;
    if (countdown.left <= 0) timeUp();
    else showCountdown();
  }, TICK_MS) };
}

export function stopCountdown() {
  if (countdown) clearInterval(countdown.timer);
  countdown = null;
}

/** What the card says, or null when nothing is counting. */
export function countdownText() {
  if (!countdown) return null;
  if (!padsReady()) return "Waiting for controllers";   // the line beside it says how many
  return `Starting in ${Math.max(0, Math.ceil(countdown.left / 1000))}…`;
}

// Only the words change: redrawing the card would replay its entrance on every tick.
export function showCountdown() {
  const line = document.querySelector(".rl-count");
  if (line && countdown) line.textContent = countdownText();
}
