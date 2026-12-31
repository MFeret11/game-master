// For our games' own pages when the night opened them (/survey?night=1), or a box on the shelf
// did (/survey?shelf=1): they go back there once the tablet says so, and keep the playlist down meanwhile. Opened from
// the console's menu, without a night, they're on their own as always.

import { MUSIC, setMusic } from "/static/shared/playlist.js";
import { post } from "/static/shared/post.js";

export const NIGHT_TITLE_MS = 2500;   // the title screen steps aside by itself: nobody is at the TV to press a button
const opener = new URLSearchParams(location.search);
const fromShelf = opener.has("shelf");
export const fromNight = opener.has("night") || fromShelf;

// Call on every state. page is this game's name in the night ("survey", "peril", "roulette").
/** @param {import("/static/shared/types").State} state  @param {string} page  @param {import("/static/shared/live.js").Live} live */
export function followNight(state, page, live) {
  if (!fromNight) return;
  const playing = fromShelf ? state.shelf?.playing : state.night?.opened?.game;
  if (playing !== page) return location.replace(fromShelf ? "/shelf" : "/tv");
  setMusic(live, MUSIC.game);
}

// Leave the game from its own screen, without a winner.
export const backToNight = () =>
  (fromShelf ? post("/api/shelf", { action: "stop_playing" }) : post("/api/night", { action: "close_game" })).catch(() => {});
