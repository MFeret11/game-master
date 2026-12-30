// The night on the TV: display only (SPEC §4). The tablet and the phones do the tapping
// (remote.js), the server decides (gamemaster/night), and this page puts on the show.
//
//   tv_state.js    the night as the server sent it, and how far the show has got
//   tv_screens.js  a screen per phase; tv_wave.js the challenges; tv_pieces.js what they're built from
//   tv_show.js     revealing what was drawn, bit by bit
//   tv_menu.js     the menu for a controller, and what to do with an unfinished night
//   tv_clock.js    the countdowns, and the song that ends a break
// This file takes each new state from the server and works out what to do about it.

import { addresses } from "/static/shared/addresses.js";
import { setServerPads } from "/static/shared/controllers.js";
import { Live } from "/static/shared/live.js";
import { sounds } from "/static/shared/sounds.js";
import { MUSIC, setMusic, musicAgain } from "/static/shared/playlist.js";
import { setClocks, songOn, startClocks, stopSong } from "/static/night/tv_clock.js";
import { askAboutOldNight, startMenu } from "/static/night/tv_menu.js";
import { SCREENS } from "/static/night/tv_screens.js";
import { isShow, onDraw, spinAgain, startShow, stopShow } from "/static/night/tv_show.js";
import { allVoted, tv } from "/static/night/tv_state.js";

const root = document.getElementById("tv");
const flash = document.getElementById("flash");

let latest = null;               // the night as last sent, also while the TV asks about an old one
let newStep = false;             // the night has moved on since the last drawing

function draw() {
  if (!tv.night || (isShow(tv.night.phase) && !tv.show)) return;   // a reveal draws itself once it starts
  root.replaceChildren(...SCREENS[tv.night.phase]());
  root.classList.toggle("new-step", newStep);
  newStep = false;
  tv.just = "";
}

// The playlist steps back while the TV has something to say.
function setLevel() {
  setMusic(live, songOn() ? MUSIC.under : isShow(tv.night.phase) ? MUSIC.low : MUSIC.full);
}

function update(now) {
  if (now.opened) return location.replace(`/${now.opened.game}?night=1`);    // one of our games: its own page takes over
  const before = tv.night, moved = !before || before.id !== now.id || before.at !== now.at;
  tv.night = now;
  setClocks();
  if (moved) {
    newStep = true;
    stopShow();
    stopSong();
  }
  if (before) react(before, now, moved);
  setLevel();
  if (moved && isShow(now.phase)) startShow();
  else if (before && !moved && now.spin && now.spin.n !== before.spin?.n) spinAgain();
  else draw();
}

// What's new since the last state: a bump, a sound, a line across the screen.
function react(before, now, moved) {
  if (before.phase === "lobby" && now.players.length > before.players.length) tv.just = `p${now.players.length - 1}`;
  if (before.phase === "draft") {
    const picked = now.players.findIndex((p, i) => p.team !== null && before.players[i]?.team === null);
    if (picked >= 0) {
      tv.just = `p${picked}`;
      sounds.reelStop();
    }
  }
  if (now.said && now.said.n !== before.said?.n) {
    announce(now.said.text);
    if (now.phase === "rest") sounds.rightAnswer(true);        // a group game: the whole room was in it
  }
  if (!moved) {
    const newly = (is) => now.matches.some((m, i) => is(m) && before.matches[i] && !is(before.matches[i]));
    if (newly(allVoted)) sounds.rumble();
    if (newly((m) => m.panel && m.winner !== null)) sounds.chosen(.05);
    now.matches.forEach((m, i) => { if (m.voted.length !== before.matches[i]?.voted.length) tv.just = `j${i}`; });
  }
  if (waveDone(now) && !waveDone(before)) sounds.right();
  if (moved && ["play", "final_play"].includes(now.phase)) sounds.gameStart();
  if (moved && now.phase === "end") sounds.champion();
}

const waveDone = (night) => night.phase === "play" && night.matches.every((m) => m.wave !== night.wave || m.winner !== null);

function announce(words) {
  flash.textContent = words;
  flash.classList.remove("show");
  void flash.offsetWidth;          // so the same animation can start over
  flash.classList.add("show");
}

const live = new Live({
  onMessage: (msg) => {
    if (msg.type === "pads") setServerPads(msg.pads);
    if (msg.type !== "state" || !msg.state.night) return;
    latest = msg.state.night;
    if (!askAboutOldNight(latest, () => update(latest))) update(latest);
  },
  onStatus: (status) => {
    document.getElementById("banner").classList.toggle("show", status === "offline");
    if (status === "online") musicAgain(live);
  },
});

onDraw(draw);
startMenu();
startClocks(() => { setLevel(); draw(); });
live.start();
addresses((info) => {
  const same = tv.info?.join_url === info.join_url && tv.info.codes === info.codes;
  tv.info = info;
  if (!same) draw();
});
