// For our games' own pages when the night opened them (/survey?night=1): they go back to
// the night once the tablet says so, and keep the playlist down meanwhile. Opened from
// the console's menu, without a night, they're on their own as always.

import { MUSIC, setMusic } from "/static/shared/playlist.js";

export const NIGHT_TITLE_MS = 2500;   // the title screen steps aside by itself: nobody is at the TV to press a button
export const fromNight = new URLSearchParams(location.search).has("night");

// Call on every state. page is this game's name in the night ("survey", "peril", "roulette").
/** @param {import("/static/shared/types").State} state  @param {string} page  @param {import("/static/shared/live.js").Live} live */
export function followNight(state, page, live) {
  if (!fromNight) return;
  if (state.night?.opened?.game !== page) return location.replace("/tv");
  setMusic(live, MUSIC.game);
}

// Leave the game from its own screen, without a winner.
export const backToNight = () => fetch("/api/night", {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "close_game" }),
}).catch(() => {});
