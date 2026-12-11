// The judge's card for Household Quarrel: a phone page with every answer on the
// board, like a game-show host's cards. Only the judge looks at it.
//
// Tap an answer to put it up on the TV. The other buttons (strike, who plays,
// next round, the bonus round's clock) are here too, so the judge can run a
// round from the phone alone. The TV's own controls keep working alongside.
//
// The answers aren't in the state every screen gets: this page asks for them
// (GET /api/survey/card) each time something changes.

import { Live, h } from "/static/live.js";

const app = document.getElementById("app");
let game = null;   // the shared state (no hidden answers)
let card = null;   // the judge's view, with them
let loading = 0;

async function act(action, extra = {}) {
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
    if (mine === loading) card = body.card;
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
      h("div", { class: "big" }, game.teams.map((t) => `${t.name} ${t.score}`).join(" · ")),
      h("div", { class: "muted" }, "Start the bonus round from the TV.")));
  } else if (card?.kind === "round") {
    parts.push(...drawRound(card.round));
  } else if (card?.kind === "bonus") {
    parts.push(...drawBonus(card.bonus));
  }
  app.replaceChildren(...parts);
}

function drawRound(r) {
  const out = [h("div", { class: "card-question" },
    h("small", {}, `Round ${r.number} of ${r.of}${r.multiplier > 1 ? ` · × ${r.multiplier}` : ""}`), r.question)];
  const phase = {
    faceoff: r.buzzed ? `${teamName(r.buzzed)} buzzed` : "Face-off: read the question",
    play: `${teamName(r.control)} playing · strikes ${r.strikes}/${r.strikes_to_steal}`,
    steal: `${teamName(3 - r.control)}: one guess to steal`,
    over: `${teamName(r.winner)} ${r.stolen ? "stole" : "won"} ${r.pot} points`,
  }[r.phase];
  out.push(h("p", { class: "card-phase" }, phase));
  out.push(h("div", { class: "card-answers" },
    ...r.answers.map((a) => h("button", {
      class: `card-answer${a.up ? " up" : ""}`, disabled: a.up,
      onclick: () => act("reveal", { rank: a.rank }),
    }, h("span", { class: "card-rank" }, a.rank), h("span", { class: "card-text" }, a.text), h("b", {}, a.points)))));
  if (r.phase === "faceoff") {
    out.push(btn("Miss ✕", () => act("strike"), "bad"),
      h("div", { class: "card-row" }, ...game.teams.map((t) => btn(`${t.name} plays`, () => act("control", { team: t.team })))));
  } else if (r.phase === "play" || r.phase === "steal") {
    out.push(btn(r.phase === "steal" ? "Steal missed ✕" : "Strike ✕", () => act("strike"), "bad"));
  } else {
    if (r.answers.some((a) => !a.up)) out.push(btn("Show the rest", () => act("reveal_rest"), "ghost"));
    out.push(btn(r.number >= r.of ? "Final scores" : "Next round", () => act("next")));
  }
  out.push(btn("Undo", () => act("undo"), "ghost", !game.can_undo));
  return out;
}

// The bonus round. During the clock: tap what the player says, question by
// question, as fast as they say it (the TV keeps it covered). After: reveal
// them one at a time.
function drawBonus(b) {
  const out = [h("p", { class: "card-phase" }, `${teamName(b.team)}: ${b.total} / ${b.target}`)];
  const player = b.player;
  const pickList = (q) => {
    const firstSaid = q.said[1]?.rank;
    return [
      h("div", { class: "card-question" }, h("small", {}, `Player ${player} · question ${q.number} of ${b.questions.length}`), q.question),
      h("div", { class: "card-answers" },
        ...q.answers.map((a) => h("button", {
          class: "card-answer", disabled: player === 2 && firstSaid === a.rank,
          onclick: () => act("bonus_pick", { rank: a.rank }),
        }, h("span", { class: "card-rank" }, a.rank), h("span", { class: "card-text" }, a.text), h("b", {}, a.points)))),
      btn("Not on the board / pass", () => act("bonus_pick", { rank: null }), "bad"),
    ];
  };
  if (b.phase.startsWith("ready")) {
    out.push(h("p", { class: "lede" }, player === 1 ? "Player 2 waits outside." : "Player 2 can't repeat player 1's answers (greyed out)."),
      btn(`Start player ${player}'s clock (${b.seconds[player]} s)`, () => act("bonus_clock")));
  } else if (b.phase.startsWith("clock")) {
    const q = b.questions.find((x) => x.number === b.answering);
    if (q) out.push(...pickList(q));
    out.push(btn("Time's up", () => act("bonus_stop"), "ghost"));
  } else if (b.phase.startsWith("judge")) {
    const q = b.questions.find((x) => x.number === b.scoring);
    if (!q) out.push(btn("Bring in player 2", () => act("bonus_next")));
    else if (q.said[player]) {
      const said = q.said[player];
      out.push(h("div", { class: "card-question" }, h("small", {}, `Reveal answer ${q.number}`), q.question),
        h("p", { class: "card-phase" }, `They said: ${said.text ?? "not on the board"} (${said.points})`),
        btn("Reveal on the TV", () => act("bonus_reveal")));
    } else {
      out.push(h("p", { class: "lede" }, "No answer recorded in time for this one."), ...pickList(q));
    }
  } else {
    out.push(h("div", { class: "hero" }, h("div", { class: "big" }, b.won ? "They did it!" : "Not this time")));
  }
  // Every question, with what each player said so far.
  out.push(h("div", { class: "card-bonus-list" },
    ...b.questions.map((q) => h("div", { class: `card-bonus-q${q.number === (b.answering ?? b.scoring) ? " now" : ""}` },
      h("b", {}, `${q.number}. ${q.question}`),
      h("small", {}, [1, 2].map((p) => q.said[p] ? `P${p}: ${q.said[p].text ?? "not on the board"} (${q.said[p].points})` : null)
        .filter(Boolean).join(" · "))))));
  out.push(btn("Undo", () => act("undo"), "ghost", !game.can_undo));
  return out;
}

const live = new Live({
  onMessage: (msg) => {
    if (msg.type !== "state") return;
    game = msg.state.survey;
    loadCard();
  },
  onStatus: (status) => document.getElementById("banner").classList.toggle("show", status === "offline"),
});
draw();
live.start();
