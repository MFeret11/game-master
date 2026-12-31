// For our games' own pages when a box on the shelf opened them (/survey?shelf=1): they go back
// there once the tablet says so, and keep the playlist down meanwhile. Opened from the console's
// menu they're on their own.

import { MUSIC, setMusic } from "/static/shared/playlist.js";
import { post } from "/static/shared/post.js";

export const SHELF_TITLE_MS = 2500;   // the title screen steps aside by itself: nobody is at the TV to press a button
export const fromShelf = new URLSearchParams(location.search).has("shelf");

// Call on every state. page is this game's name on the shelf ("survey", "peril", "roulette").
/** @param {import("/static/shared/types").State} state  @param {string} page  @param {import("/static/shared/live.js").Live} live */
export function followShelf(state, page, live) {
  if (!fromShelf) return;
  if (state.shelf?.playing !== page) return location.replace("/shelf");
  setMusic(live, MUSIC.game);
}

// Leave the game from its own screen.
export const backToShelf = () => post("/api/shelf", { action: "stop_playing" }).catch(() => {});
