// Game controllers on the TV page: every controller is a team's buzzer.
//
// Each controller picks a team first (the "Grab a controller" screen). From then
// on any face button buzzes. The judge isn't here: they run the game from their
// phone (judge.js). Start on any controller opens a small menu for the things only
// the TV can do: change teams, sound, quit.
//
// The page decides what a buzz means; this file only knows controllers and teams.
//
// Controllers come from two places: the browser (navigator.getGamepads), and on
// a console the server (gamepads.py), because the console's browser can't see them.

import { h } from "/static/live.js";
import { ask, dialogOpen, closeDialog } from "/static/ask.js";
import { titleShowing, dismissTitle } from "/static/title.js";
import { sounds, soundOn, setSound } from "/static/sounds.js";

// Standard mapping (https://w3c.github.io/gamepad/#remapping), as Xbox pads report it.
const BUTTON = { a: 0, b: 1, x: 2, y: 3, back: 8, start: 9, up: 12, down: 13, left: 14, right: 15 };
const FACE_BUTTONS = [BUTTON.a, BUTTON.b, BUTTON.x, BUTTON.y];
const STICK_DEAD_ZONE = 0.6;
const REPEAT_FIRST_MS = 380;   // hold a direction: first repeat after this long
const REPEAT_MS = 130;         // then this often
const READY_MS = 1500;         // once everyone has picked, the screen closes by itself after this long
const TEAM_SLOTS = 6;          // matches MAX_TEAMS on the server; a page can offer fewer (teamSlots)

let options = null;            // what the page passed to setupGamepads
const pads = new Map();        // gamepad index -> { team, locked, choice, used, held, repeatAt }
let lobbyOpen = false;
let closeTimer = 0;
let serverPads = null;         // [{ id, pressed: [button numbers] }] from the server, on a console

// Set up -------------------------------------------------------------------------

// options:
//   teams()        -> [{ team, name }] the game's teams right now ([] before a board exists)
//   teamSlots      how many teams a controller can pick (default TEAM_SLOTS)
//   onBuzz(team)   a controller pressed a face button
//   onTeams(teams) the picker closed; the team numbers picked (the page can add missing teams)
//   canQuit()      -> true when this screen may quit (the console launcher is running it)
//   onQuit()       someone confirmed Quit
export function setupGamepads(opts) {
  options = opts;
  window.addEventListener("gamepadconnected", (e) => {
    if (serverPads) return;   // the server's list is the one that counts
    pads.set(e.gamepad.index, newPad());
    openLobby();
  });
  window.addEventListener("gamepaddisconnected", (e) => {
    pads.delete(e.gamepad.index);
    if (lobbyOpen) drawLobby();
  });
  requestAnimationFrame(poll);
}

function newPad() {
  // choice: where the picker starts, set once it draws (see startingChoices). used: someone has
  // pressed something on it, so a spare controller lying around doesn't hold up the start.
  return { team: null, locked: false, choice: null, used: false, held: new Set(), repeatAt: 0 };
}

// The server's latest list of controllers and what's held on each (a "pads" message).
// Once the server reads the controllers, it's the only source: the browser may
// see the same controller too, and one controller must never count twice.
export function setServerPads(list) {
  serverPads = list;
  const ids = new Set(list.map((p) => `server:${p.id}`));
  for (const index of [...pads.keys()]) {
    if (!ids.has(index)) pads.delete(index);
  }
  // Act on each message as it arrives: a quick tap's press and release can
  // both land between two animation frames, and polling alone would miss it.
  if (options) for (const p of list) update(`server:${p.id}`, new Set(p.pressed), performance.now());
  if (lobbyOpen) drawLobby();
}

// Server controllers shaped like browser gamepads, so the rest of this file treats them the same.
function allGamepads() {
  if (!serverPads) return navigator.getGamepads();
  return serverPads.map((p) => ({
    index: `server:${p.id}`,
    buttons: Array.from({ length: 17 }, (_, i) => ({ pressed: p.pressed.includes(i) })),
    axes: [0, 0],
  }));
}

// Polling --------------------------------------------------------------------------

function poll(now) {
  for (const gp of allGamepads()) {
    if (gp) update(gp.index, pressedButtons(gp), now);
  }
  requestAnimationFrame(poll);
}

// One controller's buttons now: new presses act at once, held directions repeat.
function update(index, pressed, now) {
  if (!pads.has(index)) {
    pads.set(index, newPad());
    openLobby();
  }
  const pad = pads.get(index);
  for (const b of pressed) {
    if (!pad.held.has(b)) {
      pad.repeatAt = now + REPEAT_FIRST_MS;
      press(index, pad, b);
    } else if (isDirection(b) && now >= pad.repeatAt) {
      pad.repeatAt = now + REPEAT_MS;
      press(index, pad, b);
    }
  }
  pad.held = pressed;
}

function pressedButtons(gp) {
  const out = new Set();
  gp.buttons.forEach((b, i) => b.pressed && out.add(i));
  const [x = 0, y = 0] = gp.axes;
  if (y < -STICK_DEAD_ZONE) out.add(BUTTON.up);
  if (y > STICK_DEAD_ZONE) out.add(BUTTON.down);
  if (x < -STICK_DEAD_ZONE) out.add(BUTTON.left);
  if (x > STICK_DEAD_ZONE) out.add(BUTTON.right);
  return out;
}

const isDirection = (b) => [BUTTON.up, BUTTON.down, BUTTON.left, BUTTON.right].includes(b);

function press(index, pad, button) {
  // The title screen takes the first press, then the team picker shows.
  if (titleShowing()) return dismissTitle();
  if (dialogOpen()) return dialogPress(button);
  if (lobbyOpen || !pad.locked) return lobbyPress(pad, button);
  if (button === BUTTON.start) return menu();
  if (FACE_BUTTONS.includes(button)) options.onBuzz(pad.team);
}

// The team picker --------------------------------------------------------------------

function choices() {
  const named = Object.fromEntries(options.teams().map((t) => [t.team, t.name]));
  return Array.from({ length: options.teamSlots ?? TEAM_SLOTS }, (_, i) => ({
    team: i + 1, label: named[i + 1] || TEAM_DEFAULTS[i],
  }));
}
// Same order as TEAM_COLORS on the server.
const TEAM_DEFAULTS = ["Blue", "Red", "Green", "Purple", "Orange", "Pink"];

// A new controller starts on the first team nobody else is on, so one press of A is usually enough.
function startingChoices(list) {
  for (const pad of pads.values()) {
    if (pad.choice !== null) continue;
    const taken = new Set([...pads.values()].map((p) => p.choice));
    const free = list.findIndex((_, i) => !taken.has(i));
    pad.choice = Math.max(free, 0);
  }
}

function openLobby() {
  if (dialogOpen()) closeDialog();
  clearTimeout(closeTimer);
  lobbyOpen = true;
  drawLobby();
}

function changeTeams() {
  for (const pad of pads.values()) Object.assign(pad, { locked: false, used: false });
  openLobby();
}

function lobbyPress(pad, button) {
  if (!lobbyOpen) return openLobby();
  const list = choices();
  startingChoices(list);
  pad.used = true;
  if (!pad.locked && (button === BUTTON.left || button === BUTTON.right)) {
    const step = button === BUTTON.right ? 1 : -1;
    pad.choice = (pad.choice + step + list.length) % list.length;
    sounds.move();
  } else if (button === BUTTON.a && !pad.locked) {
    pad.team = list[pad.choice].team;
    pad.locked = true;
    sounds.lockIn();
  } else if (button === BUTTON.b && pad.locked) {
    pad.locked = false;
    sounds.back();
  } else if (button === BUTTON.start && pad.locked) {
    return closeLobby();
  }
  clearTimeout(closeTimer);
  if (everyoneReady()) closeTimer = setTimeout(closeLobby, READY_MS);
  drawLobby();
}

const everyoneReady = () => {
  const used = [...pads.values()].filter((p) => p.used);
  return used.length > 0 && used.every((p) => p.locked);
};

// Also called by the page when the judge starts the game or moves it on.
export function closeLobby() {
  if (!lobbyOpen) return;
  clearTimeout(closeTimer);
  lobbyOpen = false;
  document.getElementById("pad-lobby")?.remove();
  options.onTeams([...pads.values()].filter((p) => p.locked).map((p) => p.team));
}

function drawLobby() {
  document.getElementById("pad-lobby")?.remove();
  if (!lobbyOpen) return;
  const list = choices();
  startingChoices(list);
  const cards = [...pads.values()].map((pad, n) => {
    const pick = list[pad.choice];
    return h("div", { class: `pad-card team-${pick.team}${pad.locked ? " locked" : ""}` },
      h("div", { class: "pad-card-num" }, `Controller ${n + 1}`),
      h("div", { class: "pad-card-pick" },
        pad.locked ? null : h("span", { class: "pad-arrow" }, "◀"),
        h("span", {}, pick.label),
        pad.locked ? null : h("span", { class: "pad-arrow" }, "▶")),
      h("div", { class: "pad-card-hint" }, pad.locked ? "Ready ✓  (B to change)" : "A to lock in"));
  });
  const ready = everyoneReady();
  document.body.append(
    h("div", { class: "pad-lobby", id: "pad-lobby" },
      h("h1", {}, "Grab a controller"),
      h("p", { class: "pad-lobby-lede" }, "Left and right to pick your team, then A. After that, any button is your buzzer."),
      h("div", { class: "pad-cards" }, ...cards),
      h("p", { class: `pad-lobby-go${ready ? " ready" : ""}` },
        ready ? "Here we go…" : "Waiting for everyone to lock in")));
}

// The TV menu ---------------------------------------------------------------------------

async function menu() {
  sounds.press();
  const choice = await ask("Menu", [
    { label: "Back to the game", value: null },
    { label: "Change teams", value: "teams" },
    { label: soundOn() ? "Sound: on (turn off)" : "Sound: off (turn on)", value: "sound" },
    ...(options.canQuit() ? [{ label: "Quit Game Master", value: "quit", kind: "bad" }] : []),
  ]);
  if (choice === "teams") changeTeams();
  if (choice === "sound") {
    setSound(!soundOn());
    sounds.lockIn();
  }
  if (choice === "quit" && (await ask("Quit Game Master? Scores are saved.", [
    { label: "Keep playing", value: false }, { label: "Quit", value: true, kind: "bad" },
  ]))) options.onQuit();
}

// Any controller works a question on screen: up and down, A picks, B or Start backs out.
function dialogPress(button) {
  const buttons = [...document.querySelectorAll(".ask button")];
  const at = buttons.indexOf(document.activeElement);
  if (button === BUTTON.b || button === BUTTON.start) return (sounds.back(), closeDialog());
  if (button === BUTTON.a) return (sounds.press(), (buttons[at] || buttons[0]).click());
  const step = { [BUTTON.up]: -1, [BUTTON.left]: -1, [BUTTON.down]: 1, [BUTTON.right]: 1 }[button];
  if (step) {
    sounds.move();
    buttons[Math.min(buttons.length - 1, Math.max(0, at + step))].focus();
  }
}
