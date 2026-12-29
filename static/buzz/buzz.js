// The phone buzzer (SPEC §6.3). Pick your team once, then one big button.
//
// A buzz goes over the open WebSocket (the fastest path). The server takes the
// first team in and ignores the rest. The phone never sees a clue or an answer.
// Teams are numbered 1, 2, 3...; the phone remembers the number.
//
// /buzz is Peril's; /buzz?game=survey is Household Quarrel's, where only the
// face-off is buzzed (one player from each team at the front).

import { Live, h, nameSize } from "/static/shared/live.js";
import { post } from "/static/shared/post.js";
import { keepAwake } from "/static/shared/awake.js";

const app = document.getElementById("app");
const GAME = new URLSearchParams(location.search).get("game") === "survey" ? "survey" : "peril";
const TEAM_KEY = GAME === "survey" ? "gm_buzz_team_survey" : "gm_buzz_team";

/** @type {any} Peril's or Household Quarrel's, by GAME */
let game = null;
// A link can pick the team, e.g. /buzz?team=2. Otherwise the phone remembers it.
const fromUrl = Number(new URLSearchParams(location.search).get("team")) || null;
let team = fromUrl || load();
if (fromUrl) save(fromUrl, false);

function load() {
  try { return Number(localStorage.getItem(TEAM_KEY)) || null; } catch { return null; }
}
function save(value, redraw = true) {
  team = value;
  try {
    if (value) localStorage.setItem(TEAM_KEY, String(value));
    else localStorage.removeItem(TEAM_KEY);
  } catch {}
  tellServer();
  if (redraw) draw();
}

// Tell the TV which team this phone is on, so it can show who's joined.
// Sent again on every reconnect (the server forgets a phone when it drops).
function tellServer() {
  live?.send({ type: "buzzer", game: GAME, team: team && nameOf(team) ? team : null });
}

const teams = () => game?.teams || [];
const nameOf = (n) => teams().find((t) => t.team === n)?.name;

function draw() {
  // No team yet, or this game has no such team (removed, or a new game): pick one.
  if (!team || !nameOf(team)) return drawPick();
  if (GAME === "survey") return drawButton(...surveyState());
  const clue = game?.status === "board" ? game.clue : null;
  const phase = clue?.phase;
  const mine = clue?.buzzed === team;

  let label = "Wait for a clue";
  let state = "idle";
  if (phase === "wager") { label = "Double Trouble! No buzzing"; }
  else if (phase === "reading" && clue.double_trouble) { label = `Listen: ${mine ? "it's yours alone" : `only ${nameOf(clue.buzzed)} plays`}`; }
  else if (phase === "reading") { label = "Listen: buzzers open soon"; }
  else if (phase === "buzzed" && clue.double_trouble && mine) { label = "Your Double Trouble: answer out loud"; state = "mine"; }
  else if (phase === "buzzed" && clue.double_trouble) { label = `${nameOf(clue.buzzed)}'s Double Trouble`; state = "theirs"; }
  else if (phase === "open" && timeUp()) { label = "Time's up"; }
  else if (phase === "open" && missed()) { label = "Wrong answer: the others can steal"; }
  else if (phase === "open") { label = clue.missed.length ? "STEAL" : "BUZZ"; state = "live"; }
  else if (phase === "buzzed" && mine) { label = "You're in! Answer out loud"; state = "mine"; }
  else if (phase === "buzzed") { label = `${nameOf(clue.buzzed)} buzzed first`; state = "theirs"; }
  else if (phase === "revealed") { label = "Answer's up on the TV"; }
  else if (game?.status === "final") { label = "Final Peril: write it on paper"; }
  drawButton(label, state);
}

// Peril: this team already answered the clue on screen wrong.
const missed = () => Boolean(game?.clue?.missed?.includes(team));

// Household Quarrel: live only on a face-off nobody has buzzed yet.
function surveyState() {
  const r = game?.status === "rounds" ? game.round : null;
  if (game?.status === "done") return ["Final scores are up", "idle"];
  if (!r) return ["Wait for the face-off", "idle"];
  if (r.phase === "faceoff" && !r.buzzed) return ["BUZZ", "live"];
  if (r.phase === "faceoff" && r.buzzed === team) return ["You're in! Answer out loud", "mine"];
  if (r.phase === "faceoff") return [`${nameOf(r.buzzed)} buzzed first`, "theirs"];
  if (r.phase === "play") return [r.control === team ? "Your board: guess one at a time" : `${nameOf(r.control)} playing`, "idle"];
  if (r.phase === "steal") return [r.control === team ? `${nameOf(3 - team)} can steal…` : "Steal it! One guess", "idle"];
  return ["Wait for the next face-off", "idle"];
}

function drawButton(label, state) {
  app.replaceChildren(
    h("div", { class: `buzz-team team-${team}${nameSize(nameOf(team))}` }, h("span", {}, nameOf(team)),
      h("span", { class: "buzz-links" },
        h("button", { class: "link", onclick: rename }, "rename"),
        h("button", { class: "link", onclick: () => save(null) }, "switch team"))),
    h("button", { class: `buzz-button team-${team} ${state}`, onpointerdown: press }, label),
  );
}

// The buzz window closes on the server; the phone just stops showing BUZZ then.
let closesAt = null;
let closeTimer = null;
const timeUp = () => closesAt !== null && Date.now() >= closesAt;
function trackWindow() {
  const clue = game?.status === "board" ? game.clue : null;
  clearTimeout(closeTimer);
  closesAt = clue?.phase === "open" && clue.buzz_left != null ? Date.now() + clue.buzz_left * 1000 : null;
  if (closesAt) closeTimer = setTimeout(draw, closesAt - Date.now() + 50);
}

function drawPick() {
  app.replaceChildren(
    h("h1", { class: "brand" }, "Buzzer"),
    ...(teams().length
      ? [h("p", { class: "lede" }, "Which team are you on?"),
         ...teams().map((t) => h("button", { class: `buzz-pick team-${t.team}${nameSize(t.name)}`, onclick: () => save(t.team) }, t.name))]
      : [h("p", { class: "lede" }, GAME === "survey" ? "Waiting for the game to be set up on the TV…"
        : "Waiting for a Peril board on the TV…")]),
  );
}

// Teams start out named after their color; anyone on the team can rename it,
// so nobody types on the TV (a console has no keyboard).
async function rename() {
  const name = prompt("Team name", nameOf(team));
  if (name == null || name.trim() === nameOf(team)) return;
  try {
    const res = await post(`/api/${GAME}`, { action: "rename_team", team, name });
    if (!res.ok) alert((await res.json().catch(() => ({}))).message || "That name didn't work.");
  } catch {
    alert("Can't reach the server.");
  }
}

function press(e) {
  e.preventDefault();
  if (GAME === "survey" ? surveyState()[1] !== "live" : game?.clue?.phase !== "open" || timeUp() || missed()) return;
  if (live.send({ type: "buzz", game: GAME, team })) {
    try { navigator.vibrate?.(60); } catch {}
  }
}

var live = new Live({
  onMessage: (msg) => {
    if (msg.type === "hello") return tellServer();
    if (msg.type !== "state") return;
    const hadTeam = Boolean(team && nameOf(team));
    game = msg.state[GAME];
    if (hadTeam !== Boolean(team && nameOf(team))) tellServer();   // the team came or went with a new game
    if (GAME === "peril") trackWindow();
    draw();
  },
  onStatus: (status) => document.getElementById("banner").classList.toggle("show", status === "offline"),
});
draw();
live.start();
keepAwake(() => alert("This phone may fall asleep. In its settings, set the screen to stay on longer."));
