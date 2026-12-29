// Game controllers on the TV page: a buzzer for anyone who'd rather not use their phone.
//
// A controller joins by pressing Start, then picks a team (the "Grab a controller" screen,
// which only opens when someone does). Until then it isn't shown or counted, so one that's
// only charging stays out of the way, and it can still join in the middle of a game. Once
// it has a team, any face button buzzes. The judge isn't here: they run the game from their
// phone (judge.js). Start on any controller opens a small menu for what shouldn't need
// the judge's phone: a new game, change teams, change judge, sound, quit.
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
const JOIN_WAIT_MS = 6000;     // ...or after this long, while a controller that's on hasn't joined
const LATE_PICK_MS = 10000;    // mid-game, the team picker goes away by itself after this long
const REMEMBER_HOURS = 12;     // a new night: everyone picks again
const MEMORY_KEY = "gm_controller_teams";

let options = null;            // what the page passed to setupGamepads
const pads = new Map();        // controller id -> { joined, team, locked, choice, repick, held, repeatAt }
let homes = {};                // controller id -> its team, also for one that's asleep or switched off
let joins = 0;                 // how many times a controller has joined: numbers them in that order
let lobbyOpen = false;
let lobbyForAll = false;       // the picker is for everyone, not one controller joining mid-game
let settled = false;           // the picker has closed once: the teams are set
let closeTimer = 0;
let codes = null;              // the picker's codes, kept between redraws so they don't flicker
let serverPads = null;         // [{ id, pressed: [button numbers] }] from the server, on a console

// Set up -------------------------------------------------------------------------

// options:
//   game           "peril" or "survey"
//   teams()        -> [{ team, name }] the game's teams right now ([] before a board exists)
//   playing()      -> true from the start of the game to its final scores: the teams are fixed
//   started()      -> true once there's a game past its setup, being played or over
//   onNewGame()    someone confirmed New game
//   teamSlots      how many teams a controller can pick (default TEAM_SLOTS)
//   joinCodes()    the codes for the judge's phone and phone buzzers, for the picker
//   onBuzz(team)   a controller pressed a face button
//   onTeams(teams) the picker closed; the team numbers picked
//   judgeOn()      -> true while a judge's phone is on
//   onChangeJudge() someone confirmed Change judge
//   canQuit()      -> true when this screen may quit (the console launcher is running it)
//   onQuit()       someone confirmed Quit
export function setupGamepads(opts) {
  options = opts;
  homes = recall();
  window.addEventListener("gamepadconnected", (e) => {
    if (!serverPads) connect(browserId(e.gamepad));   // else the server's list is the one that counts
  });
  window.addEventListener("gamepaddisconnected", (e) => {
    pads.delete(browserId(e.gamepad));
    if (lobbyOpen) drawLobby();
  });
  requestAnimationFrame(poll);
}

const browserId = (gp) => `browser:${gp.index}`;

// A controller turned up. One that fell asleep mid-game goes straight back to its team; any
// other has to press Start to join. Neither covers up the codes for the phones, or a game.
function connect(id) {
  if (pads.has(id)) return;
  const team = homes[id] ?? null;
  const back = team !== null && (settled || options.playing());
  if (back) settled = true;
  // joined: 0 until it presses Start, then its place in the order they joined. choice: the team
  // the picker shows. repick: someone chose Change teams, so joining doesn't lock its old team in.
  pads.set(id, { joined: back ? ++joins : 0, team, locked: back, choice: team, repick: false, held: new Set(), repeatAt: 0 });
  if (lobbyOpen) drawLobby();
}

// Who's on which team, remembered ------------------------------------------------------
//
// Kept in the TV's browser for each game, with when it was last played, so the teams are
// still there after a restart or in the other game.

function memory() {
  try { return JSON.parse(localStorage.getItem(MEMORY_KEY)) || {}; } catch { return {}; }
}

// This game's controllers, or the other game's if that was played later. Only two teams can
// move from one game to the other; their order is what counts (Blue and Green become Blue and Red).
function recall() {
  const saved = memory();
  const fresh = (m) => (m && Date.now() - m.at < REMEMBER_HOURS * 3600e3 ? m : null);
  const mine = fresh(saved[options.game]);
  const other = fresh(saved[options.game === "peril" ? "survey" : "peril"]);
  if (!other || other.teams.length !== 2 || (mine && (mine.teams.length !== 2 || mine.at > other.at))) return mine?.homes || {};
  const to = mine?.teams || [1, 2];
  return Object.fromEntries(Object.entries(other.homes)
    .filter(([, team]) => other.teams.includes(team))
    .map(([id, team]) => [id, to[other.teams.indexOf(team)]]));
}

// The page calls this on every update while the game is being played. No controllers is
// remembered too, so ones from an earlier game don't come back into this one.
export function rememberTeams() {
  const teams = options.teams().map((t) => t.team);
  try {
    localStorage.setItem(MEMORY_KEY, JSON.stringify({ ...memory(), [options.game]: { at: Date.now(), teams, homes } }));
  } catch { /* they pick again next time */ }
}

// The server's latest list of controllers and what's held on each (a "pads" message).
// Once the server reads the controllers, it's the only source: the browser may
// see the same controller too, and one controller must never count twice.
export function setServerPads(list) {
  serverPads = list;
  const ids = new Set(list.map((p) => `server:${p.id}`));
  for (const id of [...pads.keys()]) {
    if (!ids.has(id)) pads.delete(id);
  }
  // Act on each message as it arrives: a quick tap's press and release can
  // both land between two animation frames, and polling alone would miss it.
  if (options) for (const p of list) update(`server:${p.id}`, new Set(p.pressed), performance.now());
  if (lobbyOpen) drawLobby();
}

// Server controllers shaped like browser gamepads, so the rest of this file treats them the same.
function allGamepads() {
  if (!serverPads) return [...navigator.getGamepads()].filter(Boolean).map((gp) => ({ id: browserId(gp), buttons: gp.buttons, axes: gp.axes }));
  return serverPads.map((p) => ({
    id: `server:${p.id}`,
    buttons: Array.from({ length: 17 }, (_, i) => ({ pressed: p.pressed.includes(i) })),
    axes: [0, 0],
  }));
}

// Polling --------------------------------------------------------------------------

function poll(now) {
  for (const gp of allGamepads()) update(gp.id, pressedButtons(gp), now);
  requestAnimationFrame(poll);
}

// One controller's buttons now: new presses act at once, held directions repeat.
function update(id, pressed, now) {
  connect(id);
  const pad = pads.get(id);
  for (const b of pressed) {
    if (!pad.held.has(b)) {
      pad.repeatAt = now + REPEAT_FIRST_MS;
      press(id, pad, b);
    } else if (isDirection(b) && now >= pad.repeatAt) {
      pad.repeatAt = now + REPEAT_MS;
      press(id, pad, b);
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

function press(id, pad, button) {
  // The title screen takes the first press, then the team picker shows.
  if (titleShowing()) return dismissTitle();
  if (dialogOpen()) return dialogPress(button);
  if (pad.locked && !inGame(pad.team)) pad.locked = false;   // the judge took its team out
  // Setting up, any controller can change the judge, joined or not: the TV says how. (X and Y
  // are swapped on some controllers, so both do it.)
  if ([BUTTON.x, BUTTON.y].includes(button) && !options.started() && !lobbyOpen && options.judgeOn()) return changeJudge();
  if (!pad.joined) {
    if (button !== BUTTON.start) return;   // charging, or lying around: only Start counts
    return isOver() && !lobbyOpen ? menu() : join(id, pad);
  }
  // Once it has joined, Start always reaches the menu when a game has started, with or without a team.
  if (button === BUTTON.start && !pad.locked && options.started()) return menu();
  if (isOver() && !lobbyOpen && button !== BUTTON.start) return;   // nothing to buzz or pick on the trophy screen
  // Mid-game, someone picking a team doesn't stop the others from buzzing.
  const picking = lobbyOpen && !(options.playing() && pad.locked);
  if (picking || !pad.locked) return lobbyPress(id, pad, button);
  if (button === BUTTON.start) return menu();
  if (FACE_BUTTONS.includes(button)) options.onBuzz(pad.team);
}

// The team picker --------------------------------------------------------------------

// Until the game starts, any team will do: the picker adds the ones it needs.
const inGame = (team) => !options.playing() || options.teams().some((t) => t.team === team);

// The teams to pick from. Once the game has started, only the ones in it.
function choices() {
  if (options.playing()) return options.teams().map((t) => ({ team: t.team, label: t.name }));
  const named = Object.fromEntries(options.teams().map((t) => [t.team, t.name]));
  return Array.from({ length: options.teamSlots ?? TEAM_SLOTS }, (_, i) => ({
    team: i + 1, label: named[i + 1] || TEAM_DEFAULTS[i],
  }));
}
// Same order as TEAM_COLORS on the server.
const TEAM_DEFAULTS = ["Blue", "Red", "Green", "Purple", "Orange", "Pink"];

// A new controller starts on the first team nobody else is on, so one press of A is usually enough.
function startingChoices(list) {
  for (const pad of joinedPads()) {
    if (list.some((c) => c.team === pad.choice)) continue;
    const taken = new Set(joinedPads().map((p) => p.choice));
    pad.choice = (list.find((c) => !taken.has(c.team)) || list[0]).team;
    pad.locked = false;
  }
}

const joinedPads = () => [...pads.values()].filter((p) => p.joined).sort((a, b) => a.joined - b.joined);

// Start on a controller that isn't in yet. One that played before gets its team back at once.
function join(id, pad) {
  if (!lobbyOpen) openLobby(!options.playing());
  pad.joined = ++joins;
  pad.choice = homes[id] ?? null;
  pad.locked = pad.choice !== null && !pad.repick;
  pad.repick = false;
  startingChoices(choices());   // unlocks it again if its old team isn't in this game
  if (pad.locked) pad.team = pad.choice;
  sounds.lockIn();
  setCloseTimer();
  drawLobby();
}

function openLobby(forAll = true) {
  if (dialogOpen()) closeDialog();
  lobbyOpen = true;
  lobbyForAll = forAll;
  codes = null;
  clearTimeout(closeTimer);
  if (options.playing()) setCloseTimer();
  drawLobby();
}

function setCloseTimer() {
  clearTimeout(closeTimer);
  const waiting = lobbyForAll && joinedPads().length < pads.size;   // someone may still press Start
  if (everyoneReady()) closeTimer = setTimeout(closeLobby, waiting ? JOIN_WAIT_MS : READY_MS);
  else if (options.playing()) closeTimer = setTimeout(closeLobby, LATE_PICK_MS);
}

// A new game is being set up: if controllers have joined but none has a team, they pick now.
export function pickTeams() {
  if (joinedPads().length && joinedPads().every((p) => !p.locked)) openLobby();
}

// Everyone presses Start again, so a controller that's been put on the charger drops out.
function changeTeams() {
  for (const pad of pads.values()) Object.assign(pad, { joined: 0, locked: false, repick: true });
  openLobby();
}

function lobbyPress(id, pad, button) {
  if (!lobbyOpen) return openLobby(!options.playing());   // mid-game, the picker waits only for this one
  const list = choices();
  startingChoices(list);
  if (!pad.locked && (button === BUTTON.left || button === BUTTON.right)) {
    const step = button === BUTTON.right ? 1 : -1;
    const at = list.findIndex((c) => c.team === pad.choice);
    pad.choice = list[(at + step + list.length) % list.length].team;
    sounds.move();
  } else if (button === BUTTON.a && !pad.locked) {
    pad.team = homes[id] = pad.choice;
    pad.locked = true;
    sounds.lockIn();
  } else if (button === BUTTON.b && pad.locked) {
    pad.locked = false;
    sounds.back();
  } else if (button === BUTTON.b) {
    pad.joined = 0;               // joined by mistake: out again
    sounds.back();
  } else if (button === BUTTON.start && pad.locked) {
    return closeLobby();
  }
  setCloseTimer();
  drawLobby();
}

const everyoneReady = () => {
  const joined = joinedPads();
  return joined.length > 0 && joined.every((p) => p.locked);
};

// The page calls this when the judge starts the game. If no controller joined, everyone is on
// a phone: one that played earlier tonight doesn't get back in without pressing Start.
export function gameStarts() {
  if (dialogOpen()) closeDialog();   // a question left open would cover the game
  if (lobbyOpen) return closeLobby();
  if (!settled) homes = {};
  settled = true;
}

// Also called by the page when the judge moves the game on.
export function closeLobby() {
  if (!lobbyOpen) return;
  clearTimeout(closeTimer);
  lobbyOpen = false;
  for (const [id, pad] of pads) {
    if (pad.joined) continue;
    if (!settled) delete homes[id];   // didn't join this game: an old pick doesn't put it in later
    else if (options.playing() && homes[id] && inGame(homes[id])) {
      // Change teams mid-game, and this one never answered: it keeps the team it had.
      Object.assign(pad, { joined: ++joins, team: homes[id], choice: homes[id], locked: true, repick: false });
    }
  }
  settled = true;
  document.getElementById("pad-lobby")?.remove();
  options.onTeams([...pads.values()].filter((p) => p.locked).map((p) => p.team));
}

// The page calls this on every update: the picker shows the game's team names and codes.
export function refreshPicker() {
  if (lobbyOpen) drawLobby();
}

function drawLobby() {
  document.getElementById("pad-lobby")?.remove();
  if (!lobbyOpen) return;
  const list = choices();
  startingChoices(list);
  const cards = joinedPads().map((pad, n) => {
    const pick = list.find((c) => c.team === pad.choice);
    return h("div", { class: `pad-card team-${pick.team}${pad.locked ? " locked" : ""}` },
      h("div", { class: "pad-card-num" }, `Controller ${n + 1}`),
      h("div", { class: "pad-card-pick" },
        pad.locked ? null : h("span", { class: "pad-arrow" }, "◀"),
        h("span", {}, pick.label),
        pad.locked ? null : h("span", { class: "pad-arrow" }, "▶")),
      h("div", { class: "pad-card-hint" }, pad.locked ? "Ready ✓  (B to change)" : "A to lock in, B to leave"));
  });
  const ready = everyoneReady();
  // Before the game, the judge and phone players join while this is up, in any order.
  if (options.started() || !options.teams().length) codes = null;
  else codes ||= h("div", { class: "pad-codes" }, ...options.joinCodes());
  document.body.append(
    h("div", { class: "pad-lobby", id: "pad-lobby" },
      h("h1", {}, "Grab a controller"),
      h("p", { class: "pad-lobby-lede" }, "Press Start to join. Left and right to pick your team, then A. After that, A, B, X or Y is your buzzer."),
      cards.length ? h("div", { class: `pad-cards${cards.length > 4 ? " many" : ""}` }, ...cards) : h("div", { class: "pad-join" }, "Press Start to join"),
      h("p", { class: `pad-lobby-go${ready ? " ready" : ""}` },
        !cards.length ? "Only controllers that press Start are in"
          : !ready ? "Waiting for everyone to lock in"
          : lobbyForAll && cards.length < pads.size ? "Anyone else? Press Start to join" : "Here we go…"),
      codes));
}

// The TV menu ---------------------------------------------------------------------------

const isOver = () => options.started() && !options.playing();

async function menu() {
  sounds.press();
  const choice = await ask("Menu", [
    { label: "Back to the game", value: null },
    ...(options.started() ? [{ label: "New game", value: "new" }] : []),
    { label: "Change teams", value: "teams" },
    ...(options.judgeOn() ? [{ label: "Change judge", value: "judge" }] : []),
    { label: soundOn() ? "Sound: on (turn off)" : "Sound: off (turn on)", value: "sound" },
    ...(options.canQuit() ? [{ label: "Quit Game Master", value: "quit", kind: "bad" }] : []),
  ]);
  if (choice === "new" && (await ask("Start a new game? These scores go away.", [
    { label: isOver() ? "Not yet" : "Keep playing", value: false }, { label: "New game", value: true, kind: "bad" },
  ])) && options.started()) options.onNewGame();   // unless the judge just started one
  if (choice === "teams") changeTeams();
  if (choice === "judge") changeJudge();
  if (choice === "sound") {
    setSound(!soundOn());
    sounds.lockIn();
  }
  if (choice === "quit" && (await ask("Quit Game Master? Scores are saved.", [
    { label: "Keep playing", value: false }, { label: "Quit", value: true, kind: "bad" },
  ]))) options.onQuit();
}

async function changeJudge() {
  sounds.press();
  if (await ask("Change the judge? The phone hosting now stops, and the TV shows the code for a new one.", [
    { label: "Keep this judge", value: false }, { label: "Change judge", value: true },
  ])) options.onChangeJudge();
}

// Any controller works a question on screen: up and down, A picks, B or Start backs out.
function dialogPress(button) {
  const buttons = [.../** @type {NodeListOf<HTMLButtonElement>} */ (document.querySelectorAll(".ask button"))];
  const at = buttons.findIndex((b) => b === document.activeElement);
  if (button === BUTTON.b || button === BUTTON.start) return (sounds.back(), closeDialog());
  if (button === BUTTON.a) return (sounds.press(), (buttons[at] || buttons[0]).click());
  const step = { [BUTTON.up]: -1, [BUTTON.left]: -1, [BUTTON.down]: 1, [BUTTON.right]: 1 }[button];
  if (step) {
    sounds.move();
    buttons[Math.min(buttons.length - 1, Math.max(0, at + step))].focus();
  }
}
