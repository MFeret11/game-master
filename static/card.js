// The judge's card for Household Quarrel: a phone page with every answer on the
// board, like a game-show host's cards. Only the judge looks at it.
//
// Tap an answer to put it up on the TV. The other buttons (who buzzed first,
// a miss or strike, play or pass, next round) are here too, so the judge can
// run a round from the phone alone. The TV's own controls keep working alongside.
//
// The answers aren't in the state every screen gets: this page asks for them
// (GET /api/survey/card) each time something changes.

import { Live, h } from "/static/live.js";

const app = document.getElementById("app");
let game = null;   // the shared state (no hidden answers)
let card = null;   // the judge's view, with them
let loading = 0;
let busy = false;

// A second tap on the same spot must not count: on a slow Wi-Fi the judge may tap again
// before the card changes, and two strikes for one wrong guess can end the round. Taps
// are ignored while one is on its way, and this long after the game moves on a step.
const STEP_PAUSE_MS = 500;
let stepAt = 0;
const steps = {};   // the step last seen in the game ("game") and on the card ("card")
function noteStep(where, r) {
  const now = JSON.stringify([game?.status, r?.number, r?.phase, r?.answering, r?.strikes, r?.faceoff_misses]);
  if (now !== steps[where]) [steps[where], stepAt] = [now, performance.now()];
}

async function act(action, extra = {}) {
  if (busy || performance.now() - stepAt < STEP_PAUSE_MS) return;
  busy = true;
  try {
    const res = await fetch("/api/survey", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, ...extra }),
    });
    if (!res.ok) flash((await res.json().catch(() => ({}))).message || "That didn't work.");
    else navigator.vibrate?.(30);
  } catch {
    flash("Can't reach the server.");
  } finally {
    busy = false;
  }
}

let flashText = "";
function flash(text) {
  flashText = text;
  draw();
  setTimeout(() => { flashText = ""; draw(); }, 3000);
}

async function loadCard() {
  const mine = ++loading;
  try {
    const body = await (await fetch("/api/survey/card", { cache: "no-store" })).json();
    if (mine === loading) {
      card = body.card;
      noteStep("card", card?.round);
    }
  } catch {}
  draw();
}

const teamName = (team) => game?.teams.find((t) => t.team === team)?.name ?? "";
const btn = (label, onClick, kind = "", disabled = false) => h("button", { class: `btn ${kind}`, onclick: onClick, disabled }, label);

function draw() {
  const parts = [h("h1", { class: "brand" }, "Judge's card"), h("p", { class: "lede" }, "Keep this screen to yourself.")];
  if (flashText) parts.push(h("p", { class: "error" }, flashText));
  if (!game || game.status === "setup") {
    parts.push(h("div", { class: "hero" }, h("div", { class: "muted" }, "Waiting for the game to start on the TV…")));
  } else if (game.status === "done") {
    parts.push(h("div", { class: "hero" }, h("div", { class: "muted" }, "Final scores are up."),
      h("div", { class: "big" }, game.teams.map((t) => `${t.name} ${t.score}`).join(" · "))));
  } else if (card?.kind === "round") {
    parts.push(...drawRound(card.round));
  }
  app.replaceChildren(...parts);
}

function drawRound(r) {
  const out = [h("div", { class: "card-question" },
    h("small", {}, `${r.sudden_death ? "Sudden death" : `Round ${r.number} of ${r.of}`}${r.multiplier > 1 ? ` · × ${r.multiplier}` : ""}`), r.question)];
  const phase = {
    faceoff: r.sudden_death ? (!r.answering ? "Sudden death: read the question" : `${teamName(r.answering)}: only #1 counts`)
      : !r.answering ? "Face-off: read the question"
      : !r.second_answer ? `${teamName(r.answering)} buzzed: their answer?`
      : r.to_beat ? `${teamName(r.answering)}: beat #${r.to_beat}?` : `${teamName(r.answering)}: anything on the board wins`,
    choose: `${teamName(r.faceoff_winner)} won the face-off: play or pass?`,
    play: `${teamName(r.control)} playing · strikes ${r.strikes}/${r.strikes_to_steal}`,
    steal: `${teamName(3 - r.control)}: one guess to steal`,
    over: `${teamName(r.winner)} ${r.stolen ? "stole" : "won"} ${r.pot} points`,
  }[r.phase];
  out.push(h("p", { class: "card-phase" }, phase));
  // Nobody can answer yet: before the first buzz, and while the winner picks play or pass.
  const waiting = (r.phase === "faceoff" && !r.answering) || r.phase === "choose";
  out.push(h("div", { class: "card-answers" },
    ...r.answers.map((a) => h("button", {
      class: `card-answer${a.up ? " up" : ""}`, disabled: a.up || waiting,
      onclick: () => act("reveal", { rank: a.rank }),
    }, h("span", { class: "card-rank" }, a.rank), h("span", { class: "card-text" }, a.text), h("b", {}, a.points)))));
  if (r.phase === "faceoff" && !r.answering) {
    out.push(h("div", { class: "card-row" }, ...game.teams.map((t) => btn(`${t.name} first`, () => act("buzz", { team: t.team }), "ghost"))));
  } else if (r.phase === "faceoff") {
    out.push(btn(r.sudden_death ? "Not #1 ✕" : "Not on the board ✕", () => act("strike"), "bad"));
  } else if (r.phase === "choose") {
    const win = r.faceoff_winner;
    out.push(h("div", { class: "card-row" },
      btn(`${teamName(win)} plays`, () => act("control", { team: win })),
      btn(`Pass to ${teamName(3 - win)}`, () => act("control", { team: 3 - win }), "ghost")));
  } else if (r.phase === "play" || r.phase === "steal") {
    out.push(btn(r.phase === "steal" ? "Steal missed ✕" : "Strike ✕", () => act("strike"), "bad"));
  } else {
    if (r.answers.some((a) => !a.up)) out.push(btn("Show the rest", () => act("reveal_rest"), "ghost"));
    out.push(btn(r.sudden_death || r.number >= r.of ? "Final scores" : "Next round", () => act("next")));
  }
  out.push(btn("Undo", () => act("undo"), "ghost", !game.can_undo));
  return out;
}

const live = new Live({
  onMessage: (msg) => {
    if (msg.type !== "state") return;
    game = msg.state.survey;
    noteStep("game", game?.round);
    loadCard();
  },
  onStatus: (status) => document.getElementById("banner").classList.toggle("show", status === "offline"),
});
draw();
live.start();
