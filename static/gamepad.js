// Game controllers on the TV page, so a console with no keyboard or mouse can run the game.
//
// Each controller picks a role first: a team's buzzer, or the one judge.
//   Team controllers can only buzz (any face button), so nobody quits or
//   resets the game by accident.
//   The judge drives the page: the d-pad (or left stick) moves between buttons,
//   A presses, B backs out of a dialog, Start opens the judge menu (change
//   controllers, quit). On a wager box, left and right change the amount and
//   A moves on to the next button.
//
// The page decides what a buzz means; this file only knows controllers,
// focus and the role picker. Keyboard and mouse keep working alongside.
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
const JUDGE = "judge";
const TEAM_SLOTS = 6;          // matches MAX_TEAMS on the server; a page can offer fewer (teamSlots)

let options = null;            // what the page passed to setupGamepads
const pads = new Map();        // gamepad index -> { role, locked, choice, held, repeatAt }
let lobbyOpen = false;
let lastFocusCenter = null;    // where the judge's cursor was, to find the nearest button after a redraw
let serverPads = null;         // [{ id, pressed: [button numbers] }] from the server, on a console

// Set up -------------------------------------------------------------------------

// options:
//   teams()        -> [{ team, name }] the game's teams right now ([] before a board exists)
//   teamSlots      how many teams a controller can pick (default TEAM_SLOTS)
//   onBuzz(team)   a team controller pressed a face button
//   onRoles(roles) the lobby closed; roles is [{ index, role }] (the page can add missing teams)
//   canQuit()      -> true when this screen may quit (the console launcher is running it)
//   onQuit()       the judge confirmed Quit
//   onNewGame()    the judge confirmed New game (scores go away)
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
  // choice: where the picker starts, set once the lobby draws (see startingChoices).
  return { role: null, locked: false, choice: null, held: new Set(), repeatAt: 0 };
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

export const hasJudge = () => [...pads.values()].some((p) => p.role === JUDGE && p.locked);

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
const DIRECTION = { [BUTTON.up]: "up", [BUTTON.down]: "down", [BUTTON.left]: "left", [BUTTON.right]: "right" };

function press(index, pad, button) {
  // The title screen takes the first press, then the controller picker shows.
  if (titleShowing()) return dismissTitle();
  if (lobbyOpen || !pad.locked) return lobbyPress(index, pad, button);
  if (pad.role === JUDGE) {
    // Any judge press shows the host's buttons again if they faded (brand.js).
    // A team's buzz doesn't: the buttons are the judge's, not the players'.
    dispatchEvent(new Event("gm-judge-press"));
    return judgePress(button);
  }
  if (FACE_BUTTONS.includes(button)) options.onBuzz(pad.role);
}

// The lobby: every controller picks a role ------------------------------------------

function choices() {
  const named = Object.fromEntries(options.teams().map((t) => [t.team, t.name]));
  const teamChoices = Array.from({ length: options.teamSlots ?? TEAM_SLOTS }, (_, i) => ({
    role: i + 1, label: named[i + 1] || TEAM_DEFAULTS[i],
  }));
  return [...teamChoices, { role: JUDGE, label: "Judge" }];
}
// Same order as TEAM_COLORS on the server.
const TEAM_DEFAULTS = ["Blue", "Red", "Green", "Purple", "Orange", "Pink"];

// A new controller starts on Judge if no other controller is on it, else on the first team.
// So the first controller picked up is already the judge: one press of A.
function startingChoices(list) {
  for (const [index, pad] of pads) {
    if (pad.choice !== null) continue;
    const judgeAt = list.findIndex((c) => c.role === JUDGE);
    const judgeSpoken = [...pads.entries()].some(([i, p]) => i !== index && p.choice === judgeAt);
    pad.choice = judgeSpoken ? 0 : judgeAt;
  }
}

function judgeTakenBy(index) {
  return [...pads.entries()].some(([i, p]) => i !== index && p.role === JUDGE && p.locked);
}

function openLobby() {
  if (dialogOpen()) closeDialog();
  lobbyOpen = true;
  drawLobby();
}

export function changeControllers() {
  for (const pad of pads.values()) pad.locked = false;
  openLobby();
}

function lobbyPress(index, pad, button) {
  if (!lobbyOpen) return openLobby();
  const list = choices();
  startingChoices(list);
  if (!pad.locked && (button === BUTTON.left || button === BUTTON.right)) {
    const step = button === BUTTON.right ? 1 : -1;
    do pad.choice = (pad.choice + step + list.length) % list.length;
    while (list[pad.choice].role === JUDGE && judgeTakenBy(index));
    sounds.move();
  } else if (button === BUTTON.a && !pad.locked) {
    if (list[pad.choice].role === JUDGE && judgeTakenBy(index)) return;
    pad.role = list[pad.choice].role;
    pad.locked = true;
    sounds.lockIn();
  } else if (button === BUTTON.b && pad.locked) {
    pad.locked = false;
    sounds.back();
  } else if (button === BUTTON.start && pad.locked && pad.role === JUDGE && everyoneReady()) {
    return closeLobby();
  }
  drawLobby();
}

const everyoneReady = () => [...pads.values()].every((p) => p.locked) && hasJudge();

function closeLobby() {
  lobbyOpen = false;
  document.getElementById("pad-lobby")?.remove();
  options.onRoles([...pads.entries()].map(([index, p]) => ({ index, role: p.role })));
  focusSomething();
}

function drawLobby() {
  document.getElementById("pad-lobby")?.remove();
  if (!lobbyOpen) return;
  const list = choices();
  startingChoices(list);
  const cards = [...pads.entries()].map(([index, pad], n) => {
    const pick = list[pad.choice];
    const cls = pick.role === JUDGE ? "judge" : `team-${pick.role}`;
    return h("div", { class: `pad-card ${cls}${pad.locked ? " locked" : ""}` },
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
      h("p", { class: "pad-lobby-lede" },
        "Left and right to pick a team or Judge, then A. Team controllers only buzz. ",
        "The one Judge runs the game."),
      h("div", { class: "pad-cards" }, ...cards),
      h("p", { class: `pad-lobby-go${ready ? " ready" : ""}` },
        ready ? "Judge: press Start to play" : hasJudge() ? "Waiting for everyone to lock in…" : "Someone has to be the Judge")));
}

// The judge drives the page ---------------------------------------------------------

function judgePress(button) {
  if (button === BUTTON.start) return dialogOpen() ? null : (sounds.press(), judgeMenu());
  if (button === BUTTON.b && dialogOpen()) return (sounds.back(), closeDialog());
  const el = document.activeElement;
  if (isDirection(button)) {
    // A number box (a wager): left and right change the amount, up and down move on.
    if (el?.matches?.("input[type=number]") && (button === BUTTON.left || button === BUTTON.right)) {
      sounds.move();
      return nudgeNumber(el, button === BUTTON.right ? 1 : -1);
    }
    const from = document.activeElement;
    moveFocus(DIRECTION[button]);
    if (document.activeElement !== from) sounds.move();
    return;
  }
  if (button === BUTTON.a) {
    if (!focusable().includes(el)) return focusSomething();
    sounds.press();
    if (el.matches("button")) el.click();
    // A on a wager box means "that's the amount": on to the next button
    // (left and right are busy changing the amount, so they can't move on).
    else if (el.matches("input[type=number]")) {
      const list = focusable();
      setFocus(list.slice(list.indexOf(el) + 1).find((x) => x.matches("button")));
    }
  }
}

async function judgeMenu() {
  const quit = options.canQuit();
  const choice = await ask("Judge menu", [
    { label: "Back to the game", value: null },
    ...(options.onNewGame ? [{ label: "New game", value: "new" }] : []),
    { label: "Change controllers", value: "roles" },
    { label: soundOn() ? "Sound: on (turn off)" : "Sound: off (turn on)", value: "sound" },
    ...(quit ? [{ label: "Quit Game Master", value: "quit", kind: "bad" }] : []),
  ]);
  if (choice === "roles") changeControllers();
  if (choice === "new" && (await ask("Start a new game? This one's scores go away.", [
    { label: "Keep playing", value: false }, { label: "New game", value: true, kind: "bad" },
  ]))) options.onNewGame();
  if (choice === "sound") {
    setSound(!soundOn());
    sounds.lockIn();
  }
  if (choice === "quit" && (await ask("Quit Game Master? Scores are saved.", [
    { label: "Keep playing", value: false }, { label: "Quit", value: true, kind: "bad" },
  ]))) options.onQuit();
}

function nudgeNumber(input, direction) {
  const step = Number(input.step) || 1;
  const min = input.min === "" ? -Infinity : Number(input.min);
  const max = input.max === "" ? Infinity : Number(input.max);
  // Land on round numbers (multiples of the step), but always allow the limits. From an
  // odd amount (a limit like $5 or $1,350) the next round number is less than a step away.
  const from = input.value === "" ? (direction > 0 ? min : max) : Number(input.value) + direction;
  const next = (direction > 0 ? Math.ceil(from / step) : Math.floor(from / step)) * step;
  input.value = String(Math.min(max, Math.max(min, Number.isFinite(next) ? next : 0)));
}

// Focus: everything the judge can reach, and moving between them --------------------

function scope() {
  return document.querySelector(".ask") || document;
}

function focusable() {
  return [...scope().querySelectorAll("button:not([disabled]), input[type=number]")]
    .filter((el) => el.offsetParent !== null && !el.closest(".pad-lobby"));
}

const center = (el) => {
  const r = el.getBoundingClientRect();
  return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
};

function setFocus(el) {
  if (!el) return;
  el.focus({ preventScroll: false });
  el.classList.add("pad-focus");
  lastFocusCenter = center(el);
}

document.addEventListener("focusout", (e) => e.target.classList?.remove("pad-focus"));

// After a redraw the focused button is gone: pick the page's suggestion
// (data-pad-default), else the button nearest to where the cursor was.
export function focusSomething() {
  if (!hasJudge() || lobbyOpen) return;
  const list = focusable();
  if (!list.length) return;
  if (list.includes(document.activeElement)) return;
  const preferred = scope().querySelector("[data-pad-default]:not([disabled])");
  if (preferred && list.includes(preferred)) return setFocus(preferred);
  if (!lastFocusCenter) return setFocus(list[0]);
  let best = list[0], bestDistance = Infinity;
  for (const el of list) {
    const c = center(el);
    const d = Math.hypot(c.x - lastFocusCenter.x, c.y - lastFocusCenter.y);
    if (d < bestDistance) [best, bestDistance] = [el, d];
  }
  setFocus(best);
}

// The nearest button in that direction, favoring ones straight ahead.
function moveFocus(direction) {
  const list = focusable();
  const from = document.activeElement;
  if (!list.includes(from)) return focusSomething();
  const a = center(from);
  let best = null, bestScore = Infinity;
  for (const el of list) {
    if (el === from) continue;
    const b = center(el);
    const dx = b.x - a.x, dy = b.y - a.y;
    const ahead = { up: -dy, down: dy, left: -dx, right: dx }[direction];
    const side = direction === "up" || direction === "down" ? Math.abs(dx) : Math.abs(dy);
    if (ahead <= 2) continue;
    const score = ahead + side * 2.5;
    if (score < bestScore) [best, bestScore] = [el, score];
  }
  if (best) setFocus(best);
}

// Redraws replace buttons; keep the judge's cursor on something.
new MutationObserver(() => requestAnimationFrame(focusSomething))
  .observe(document.body, { childList: true, subtree: true });
