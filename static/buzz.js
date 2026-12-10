// The phone buzzer (SPEC §6.3). Pick your team once, then one big button.
//
// A buzz goes over the open WebSocket (the fastest path). The server takes the
// first team in and ignores the rest. The phone never sees a clue or an answer.
// Teams are numbered 1, 2, 3...; the phone remembers the number.

import { Live, h } from "/static/live.js";

const app = document.getElementById("app");
const TEAM_KEY = "gm_buzz_team";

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
  if (redraw) draw();
}

const teams = () => game?.teams || [];
const nameOf = (n) => teams().find((t) => t.team === n)?.name;

function draw() {
  // No team yet, or this game has no such team (removed, or a new game): pick one.
  if (!team || !nameOf(team)) return drawPick();
  const clue = game?.status === "board" ? game.clue : null;
  const phase = clue?.phase;
  const mine = clue?.buzzed === team;

  let label = "Wait for a clue";
  let state = "idle";
  if (phase === "wager") { label = "Daily Double! No buzzing"; }
  else if (phase === "buzzed" && clue.daily_double && mine) { label = "Your Daily Double: answer out loud"; state = "mine"; }
  else if (phase === "buzzed" && clue.daily_double) { label = `${nameOf(clue.buzzed)}'s Daily Double`; state = "theirs"; }
  else if (phase === "open" && timeUp()) { label = "Time's up"; }
  else if (phase === "open") { label = "BUZZ"; state = "live"; }
  else if (phase === "buzzed" && mine) { label = "You're in! Answer out loud"; state = "mine"; }
  else if (phase === "buzzed") { label = `${nameOf(clue.buzzed)} buzzed first`; state = "theirs"; }
  else if (phase === "revealed") { label = "Answer's up on the TV"; }
  else if (game?.status === "final") { label = "Final Jeopardy: write it on paper"; }

  app.replaceChildren(
    h("div", { class: `buzz-team team-${team}` }, nameOf(team),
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
         ...teams().map((t) => h("button", { class: `buzz-pick team-${t.team}`, onclick: () => save(t.team) }, t.name))]
      : [h("p", { class: "lede" }, "Waiting for the laptop to set up a Jeopardy board…")]),
  );
}

// Teams start out named after their color; anyone on the team can rename it,
// so nobody types on the TV (a console has no keyboard).
async function rename() {
  const name = prompt("Team name", nameOf(team));
  if (name == null || name.trim() === nameOf(team)) return;
  try {
    const res = await fetch("/api/jeopardy", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "rename_team", team, name }),
    });
    if (!res.ok) alert((await res.json().catch(() => ({}))).message || "That name didn't work.");
  } catch {
    alert("Can't reach the server.");
  }
}

function press(e) {
  e.preventDefault();
  if (game?.clue?.phase !== "open" || timeUp()) return;
  if (live.send({ type: "buzz", team })) {
    try { navigator.vibrate?.(60); } catch {}
  }
}

const live = new Live({
  onMessage: (msg) => {
    if (msg.type !== "state") return;
    game = msg.state.jeopardy;
    trackWindow();
    draw();
  },
  onStatus: (status) => document.getElementById("banner").classList.toggle("show", status === "offline"),
});
draw();
live.start();
