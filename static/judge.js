// The judge's phone: one page that runs whichever game is on the TV.
//
// The judge hosts and doesn't play. Every step looks the same, so there's nothing
// to hunt for:
//
//   scores             always on top
//   cue                one line: what to do right now, in the color of the team it's about
//   say                a line to say to the room, for players who don't know the game
//   body               what to read out, or what to pick from
//   actions            the next step, big, in thumb reach
//   Undo  ·  More      Undo says what it will take back; More has the rare things
//
// The judge is performing, not staring at a phone, so slips are expected:
//   - Anything the room can't un-see (an answer, a square) takes two taps in two
//     different places: pick it, then the button at the bottom.
//   - Wrong is always on the left and right on the right, and nothing moves as you pick.
//   - A tap right after a step doesn't count, for longer where it would do harm (hold).
//   - Undo takes back anything, one step at a time; Fix a score covers old mistakes.
//
// judge_peril.js and judge_survey.js decide what each step shows. The answers aren't
// in the state every screen gets: this page asks for them (GET /api/<game>/card)
// each time something changes.

import { Live, h } from "/static/live.js";
import { ask, dialogOpen } from "/static/ask.js";
import { keepAwake } from "/static/awake.js";
import * as peril from "/static/judge_peril.js";
import * as survey from "/static/judge_survey.js";

const app = document.getElementById("app");
const GAMES = { peril, survey };

let state = null;     // everything the server sent last
let card = null;      // the current game's answers, for the judge only
let loading = 0;
let busy = false;
let drawnKey = "";
let shownStep = "";
let stepAt = 0;
let hold = 0;         // how long after a step the big buttons take no taps
let stateAt = 0;      // when the state arrived: countdowns run from here
let clock = null;     // { deadline, up } while a countdown is on screen
let fixing = null;    // { team, amount } while fixing a score by hand

// A double tap must not count twice: the next step's button is often right where the
// last one was. After a step the buttons fade in and take taps once they're solid.
const STEP_PAUSE_MS = 350;
export const LONG_HOLD_MS = 1100;   // where a second tap would skip something the room should see

const current = () => GAMES[state?.on_tv] || null;
const game = () => state?.[state.on_tv] || null;

async function act(action, extra = {}) {
  const pause = action === "undo" ? STEP_PAUSE_MS : hold;   // a slip can be taken back right away
  if (busy || performance.now() - stepAt < pause) return false;
  busy = true;
  try {
    const res = await fetch(`/api/${state.on_tv}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, ...extra }),
    });
    if (!res.ok) flash((await res.json().catch(() => ({}))).message || "That didn't work.");
    else navigator.vibrate?.(30);
    return res.ok;
  } catch {
    flash("Can't reach the game. Is the phone on the house Wi-Fi?");
    return false;
  } finally {
    busy = false;
  }
}

let flashTimer = 0;
function flash(text) {
  document.querySelector(".host-flash")?.remove();
  document.body.append(h("div", { class: "host-flash", role: "alert" }, text));
  clearTimeout(flashTimer);
  flashTimer = setTimeout(() => document.querySelector(".host-flash")?.remove(), 3500);
}

const sure = (question, yes) => ask(question, [{ label: "Cancel", value: false }, { label: yes, value: true, kind: "bad" }]);

async function loadCard() {
  const mine = ++loading;
  if (current()) {
    try {
      const body = await (await fetch(`/api/${state.on_tv}/card`, { cache: "no-store" })).json();
      if (mine !== loading) return;
      card = body.card;
    } catch { /* the banner says it's offline; the next state asks again */ }
  }
  draw();
}

// Drawing --------------------------------------------------------------------------

// What the two games' screens are built from.
const kit = {
  act, sure, flash,
  redraw: () => draw(true),
  LONG_HOLD_MS,
  // Seconds left of a countdown the server sent with the state.
  left: (seconds) => seconds - (Date.now() - stateAt) / 1000,
  // Holds the place of a button until there's something to press, so nothing moves.
  waiting: (label) => h("button", { class: "host-btn wait", disabled: true }, label),
  amount: amountPicker,
  // A big button. kind: "" (gold, the next step), "good", "bad" or "ghost".
  button: (label, onClick, kind = "", small = null) =>
    h("button", { class: `host-btn ${kind}`, onclick: onClick }, label, small ? h("small", {}, small) : null),
  // Team buttons side by side. off: teams that can't be picked now.
  teams: (teams, onPick, { picked = null, off = [] } = {}) =>
    h("div", { class: "host-teams" }, ...teams.map((t) =>
      h("button", { class: `host-team team-${t.team}${picked === t.team ? " on" : ""}`, disabled: off.includes(t.team),
        onclick: () => onPick(t.team) }, t.name))),
  async rename(team) {
    const name = prompt("Team name", team.name);
    if (name != null && name.trim() !== team.name) await act("rename_team", { team: team.team, name });
  },
};

// An amount with − and +, shortcuts, and a box to type in. entry.amount holds it.
function amountPicker(entry, { min, max, step, shortcuts = [] }) {
  const set = (n) => {
    entry.amount = Math.min(max, Math.max(min, Math.round(n) || 0));
    draw(true);
  };
  const by = (direction) => {   // lands on round numbers, but always allows the limits
    const next = direction > 0 ? Math.floor(entry.amount / step) + 1 : Math.ceil(entry.amount / step) - 1;
    set(next * step);
  };
  return [
    h("div", { class: "host-amount" },
      h("button", { onclick: () => by(-1), "aria-label": "Less" }, "−"),
      h("input", { type: "number", inputmode: "numeric", value: entry.amount, min, max, "aria-label": "Amount",
        onfocus: (e) => e.target.select(),
        // Kept as it's typed, so pressing a button right after typing uses it.
        oninput: (e) => { entry.amount = Math.min(max, Math.max(min, Math.round(Number(e.target.value)) || 0)); },
        onchange: (e) => { e.target.value = entry.amount; },   // no redraw: it would eat the tap that left the box
        onkeydown: (e) => e.key === "Enter" && e.target.blur() }),
      h("button", { onclick: () => by(1), "aria-label": "More" }, "+")),
    shortcuts.length ? h("div", { class: "host-choice" }, ...shortcuts.map(([label, n]) => h("button", { onclick: () => set(n) }, label))) : null,
  ];
}

// "That answer two clues ago was right after all": a score put right by hand.
function fixScreen(g) {
  const team = g.teams.find((t) => t.team === fixing.team);
  const { points, FIX_STEP } = current();
  const send = async (sign) => (await act("fix_score", { team: team.team, amount: sign * fixing.amount })) && stopFixing();
  return {
    cue: team ? `${team.name} has ${points(team.score)}` : "Whose score is wrong?",
    team: team?.team,
    body: [
      kit.teams(g.teams, (t) => { fixing.team = t; draw(true); }, { picked: fixing.team }),
      ...(team ? amountPicker(fixing, { min: 0, max: 100 * FIX_STEP, step: FIX_STEP }) : []),
      h("button", { class: "host-add", onclick: stopFixing }, "Never mind, back to the game"),
    ],
    actions: team ? [kit.button("− Take away", () => send(-1), "bad", points(fixing.amount)), kit.button("+ Give", () => send(1), "good", points(fixing.amount))] : [],
  };
}
function stopFixing() {
  fixing = null;
  draw(true);
}

function draw(force = false) {
  const g = game();
  const key = JSON.stringify([state?.on_tv, g, card], (k, v) => (k.endsWith("_left") && k !== "clues_left" ? undefined : v));
  if (!force && key === drawnKey) return;
  drawnKey = key;

  // { cue, say, team, seconds, body, actions, more, hold }: see the two games' screen().
  const s = !state ? { cue: "Connecting…" }
    : state.on_tv === "roulette" ? { cue: "Cabinet of Challenge", body: [note("This one runs from the controllers. Nothing to do here.")] }
    : !current() ? { cue: "Open a game on the TV", body: [note("This page follows along by itself.")] }
    : fixing && g ? fixScreen(g)
    : current().screen(g, card, kit);
  const actions = (s.actions || []).filter(Boolean);
  const more = (s.more || []).filter(Boolean);
  const started = g && g.status !== "setup";
  if (started && !fixing) more.unshift({ label: "Fix a score", run: () => { fixing = { team: null, amount: current().FIX_STEP }; draw(true); } });
  if (g?.undo && !started) more.push({ label: "Bring back the last game", run: () => act("undo") });

  const scroll = app.querySelector(".host-body")?.scrollTop || 0;
  // A new step, not just something picked on the same one.
  const step = JSON.stringify([state?.on_tv, s.cue, g?.id, g?.status, g?.clue?.id, g?.clue?.phase, g?.round?.number, g?.round?.phase, g?.round?.strikes, Boolean(fixing)]);
  const moved = step !== shownStep;
  if (moved) {
    [shownStep, stepAt, hold] = [step, performance.now(), s.hold || STEP_PAUSE_MS];
    app.style.setProperty("--hold", `${hold}ms`);
    setTimeout(() => app.classList.remove("stepping"), hold);
  }
  app.classList.toggle("stepping", performance.now() - stepAt < hold);

  clock = s.seconds == null ? null : { deadline: stateAt + s.seconds * 1000, up: kit.left(s.seconds) <= 0 };
  app.replaceChildren(
    g ? h("header", { class: "host-scores" }, ...g.teams.map((t) =>
      h("div", { class: `host-score team-${t.team}${s.team === t.team ? " lit" : ""}` },
        h("span", {}, t.name), h("b", {}, current().points(t.score))))) : h("header", {}),
    h("div", { class: "host-top" },
      h("div", { class: `host-cue${s.team ? ` team-${s.team}` : ""}` }, h("span", {}, s.cue), clock ? h("b", { class: "host-clock" }) : null),
      s.say ? h("p", { class: "host-say" }, `“${s.say}”`) : null),
    h("section", { class: "host-body" }, ...(s.body || []).filter(Boolean)),
    h("footer", { class: "host-foot" },
      h("div", { class: "host-actions" }, ...actions),
      h("div", { class: "host-extra" },
        g?.undo && started && !fixing ? h("button", { class: "host-undo", onclick: () => act("undo") }, h("b", {}, "↶ Undo"), h("small", {}, g.undo)) : h("span", {}),
        more.length ? h("button", { class: "host-more", onclick: () => openMore(more) }, "More…") : null)));
  if (!moved) app.querySelector(".host-body").scrollTop = scroll;
  tick();
}

const note = (text) => h("p", { class: "host-note" }, text);

async function openMore(more) {
  const run = await ask("More", [{ label: "Back", value: null }, ...more.map((m) => ({ label: m.label, value: m.run, kind: m.kind }))]);
  await run?.();
}

function tick() {
  const el = app.querySelector(".host-clock");
  if (!el || !clock) return;
  const left = Math.max(0, Math.ceil((clock.deadline - Date.now()) / 1000));
  el.textContent = left ? `${left}` : "Time!";
  el.classList.toggle("up", left === 0);
  if (left === 0 && !clock.up) draw(true);   // time's up can change the buttons
}
setInterval(tick, 200);

// Live updates ----------------------------------------------------------------------

const live = new Live({
  onMessage: (msg) => {
    if (msg.type === "hello") live.send({ type: "judge" });   // the TV shows the judge is here
    if (msg.type !== "state") return;
    if (state && state.on_tv !== msg.state.on_tv) card = null;
    state = msg.state;
    stateAt = Date.now();
    document.body.classList.toggle("quarrel", state.on_tv === "survey");
    loadCard();
  },
  onStatus: (status) => document.getElementById("banner").classList.toggle("show", status === "offline"),
});
draw(true);
live.start();
keepAwake(() => flash("This phone may fall asleep. In its settings, set the screen to stay on longer."));

// A back swipe in the middle of a show must not leave the page (or land on the camera app).
function stayHere() {
  history.pushState({ judge: true }, "");
}
addEventListener("pointerdown", stayHere, { once: true });   // browsers only count it after a touch
addEventListener("popstate", stayHere);
