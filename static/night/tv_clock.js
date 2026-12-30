// The TV's countdowns (half a round, a break, the spotlight's timer) and the "come sit down" song.
//
// The server says how many seconds are left; from then on this screen's own clock counts.

import { jingle, sounds } from "/static/shared/sounds.js";
import { act, tv } from "/static/night/tv_state.js";

const TICK_MS = 250;
const ASK_AGAIN_MS = 3000;       // the end of a break didn't get through: say it again
const JINGLE_EVERY_S = 3.2;

const ends = { night: 0, spot: 0 };   // when each runs out, by this screen's clock
const rung = {};                      // countdowns that have run out, so each rings once
let singing = false;
/** @type {HTMLAudioElement | null} */
let ownSong = null;                   // the group's own song
let songChanged = () => {};

/** A new state from the server: its countdowns start from here. */
export function setClocks() {
  const { left, spot } = tv.night;
  ends.night = Date.now() + (left ?? 0) * 1000;
  ends.spot = Date.now() + (spot?.left ?? 0) * 1000;
}

const secondsTo = (which) => Math.max(0, Math.ceil((ends[which] - Date.now()) / 1000));

/** The end of a break, when the song plays. */
export const inSong = () => tv.night.phase === "rest" && secondsTo("night") <= tv.night.song;
export const songOn = () => singing;

export function clockText(which) {
  const { phase, spot } = tv.night;
  const left = which === "spot" && !spot.going ? spot.left : secondsTo(which);
  if (inSong()) return String(left);
  return left || phase === "rest" ? `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` : "Time!";
}

/** Keep every [data-clock] on the page right. changed() is called when the song starts or stops. */
export function startClocks(changed) {
  songChanged = changed;
  setInterval(() => {
    if (!tv.night) return;
    for (const el of /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll("[data-clock]"))) {
      el.textContent = clockText(el.dataset.clock);
    }
    const { phase, at, spot } = tv.night;
    if (phase === "rest") {
      if (inSong() && !singing) startSong();
      if (!inSong() && singing) stopSong();        // someone added five minutes
      if (!secondsTo("night")) endBreak();
    }
    if (phase === "play" && !spot && !secondsTo("night")) once(`play${at}`, sounds.timeUp);
    if (spot?.going && !secondsTo("spot")) once(`spot${ends.spot}`, sounds.timeUp);
  }, TICK_MS);
}

function once(key, ring) {
  if (rung[key]) return;
  rung[key] = true;
  ring();
}

function endBreak() {
  const key = `rest${tv.night.at}`;
  once(key, () => {
    act("rest_over");
    setTimeout(() => { delete rung[key]; }, ASK_AGAIN_MS);
  });
}

// "Come sit down": always the same song, so people learn what it means.
function startSong() {
  singing = true;
  if (tv.night.own_song) {
    ownSong = new Audio("/api/night/song");
    ownSong.play().catch(() => sounds.champion());   // the browser wants a click first: the jingle needs none
  } else {
    sounds.champion();
    for (let at = JINGLE_EVERY_S; at < tv.night.song - 1; at += JINGLE_EVERY_S) {
      setTimeout(() => { if (singing) jingle("start"); }, at * 1000);
    }
  }
  songChanged();
}

export function stopSong() {
  if (!singing) return;
  singing = false;
  ownSong?.pause();
  ownSong = null;
  songChanged();
}
