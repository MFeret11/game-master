// The night's menu on the TV, for a controller: Start opens it. So there's always a way on, or
// out, with no phone or tablet around. The same goes for a night that was left unfinished: the
// TV asks about it when Game Night is opened again.

import { ask, closeDialog, dialogOpen } from "/static/shared/ask.js";
import { readControllers } from "/static/shared/controllers.js";
import { dialogPress } from "/static/shared/dialog_pad.js";
import { post } from "/static/shared/post.js";
import { act, tv } from "/static/night/tv_state.js";

const SEEN = "gm-night-opened";  // in sessionStorage, which lasts until the console closes the browser

export function startMenu() {
  readControllers({ press: (_, button) => (dialogOpen() ? dialogPress(button) : button === "start" && menu()) });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !dialogOpen()) menu(); });
}

async function menu() {
  if (!tv.night) return;
  const { players, undo } = tv.night;
  const choice = await ask("Menu", [
    { label: "Carry on", value: null },
    ...(undo ? [{ label: `Undo ${undo}`, value: "undo" }] : []),
    ...(players.length ? [{ label: "Start a new night", value: "new" }] : []),
    ...(tv.info?.can_quit ? [{ label: "Quit (the night is saved)", value: "quit" }] : []),
  ]);
  if (choice === "undo") act("undo");
  if (choice === "quit") post("/api/quit").catch(() => {});
  if (choice === "new" && await ask("Start a new night? This one's players and scores go away.", [
    { label: "Keep this one", value: false }, { label: "New night", value: true, kind: "bad" }])) newNight();
}

const newNight = () => act("new");

// An unfinished night ------------------------------------------------------------------------

let asking = null;               // the step of the night the question is about, while it's up

/** Is the TV still waiting to hear what to do with an unfinished night? If so, it shows nothing else.
 * carryOn(): it has been answered. */
export function askAboutOldNight(night, carryOn) {
  if (asking) {
    if (asking !== `${night.id}/${night.at}`) closeDialog();       // someone went on with it on the tablet
    return true;
  }
  if (sessionStorage.getItem(SEEN)) return false;
  sessionStorage.setItem(SEEN, "yes");
  if (["lobby", "end"].includes(night.phase)) return false;
  asking = `${night.id}/${night.at}`;
  const where = night.round ? `round ${night.round} of ${night.rounds}, ` : "";
  ask(`There's an unfinished night: ${where}${night.players.length} people. Carry on with it?`, [
    { label: "Carry on", value: false, kind: "first" }, { label: "Start a new night", value: true, kind: "ghost" }]).then(async (fresh) => {
    if (fresh) await post("/api/night", { action: "new" }).catch(() => {});
    asking = null;
    carryOn();
  });
  return true;
}
