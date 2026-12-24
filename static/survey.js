// Household Quarrel on the TV (gamemaster/survey.py). Like Peril, this one
// page is both the big screen and the controls.
//
// The TV never gets an answer before it's up: the server leaves the words out.
// The judge reads them off the judge's card, a phone page (/card), and puts
// answers up from there. The tiles on the TV can be pressed too (by number),
// for a judge holding a paper list or once the round is over.
//
// Keys:  1, 2 = that team buzzes   X = strike (or a miss)   U = undo
// Game controllers (gamepad.js): each one is a team's buzzer or the judge.

import { Live, h } from "/static/live.js";
import * as fx from "/static/fx.js";
import { setupGamepads, setServerPads } from "/static/gamepad.js";
import { ask, dialogOpen } from "/static/ask.js";
import { showTitle, TITLES } from "/static/title.js";
import { phoneBadge, phonesChanged } from "/static/phones.js";
import { sounds } from "/static/sounds.js";
import { gameLogo, winnerScreen } from "/static/brand.js";

const $ = (id) => document.getElementById(id);
const KEYS = { strike: "x", undo: "u" };
const TITLE = TITLES.quarrel;
const BOARD_SLOTS = 8;            // two columns of four, like survey.MAX_ANSWERS
const MULTIPLIER_NAMES = { 2: "Double points", 3: "Triple points" };

let game = null;        // the latest Household Quarrel view from the server
let drawnKey = "";
let busy = false;
let flipping = new Set();   // ranks that just went up, so their tiles flip over

// The same button press must not count twice: when the game moves on a step, the next
// step's button is often right where the last one was. Buttons ignore presses this long
// after a step, so a double press can't mark an answer nobody has heard yet.
const STEP_PAUSE_MS = 500;
let step = "";
let stepAt = 0;
const justMoved = () => performance.now() - stepAt < STEP_PAUSE_MS;
function noteStep() {
  const r = game?.round;
  const now = JSON.stringify([game?.id, game?.status, r?.number, r?.phase, r?.answering, r?.strikes, r?.faceoff_misses]);
  if (now !== step) [step, stepAt] = [now, performance.now()];
}

// A press while a takeover (a cheer, a big X) is up only waves it away; it never also
// presses the button underneath, which the judge can't see yet.
function onlyClears() {
  if (fx.showing()) {
    fx.dismiss();
    return true;
  }
  return fx.justEnded() || justMoved();
}

// Server calls -----------------------------------------------------------------

async function act(action, extra = {}) {
  if (busy && action !== "buzz") return false;
  busy = action !== "buzz";
  try {
    const res = await fetch("/api/survey", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, ...extra }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) showToast(body.message || "That didn't work.");
    return res.ok;
  } catch {
    showToast("Can't reach the server.");
    return false;
  } finally {
    if (action !== "buzz") busy = false;
  }
}

let toastTimer = null;
function showToast(text, ms = 3500) {
  $("toast").textContent = text;
  $("toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("show"), ms);
}

// Drawing ----------------------------------------------------------------------

const teamName = (team) => game.teams.find((t) => t.team === team)?.name ?? "";
const teamClass = (team) => `team-${team}`;
const other = (team) => 3 - team;

function button(label, onClick, { key, kind = "", disabled = false, padDefault = false } = {}) {
  return h("button", { class: `btn ${kind}`, onclick: () => onlyClears() || onClick(), disabled, "data-pad-default": padDefault },
    label, key ? h("kbd", {}, key === " " ? "Space" : key.toUpperCase()) : null);
}

const sure = (question, yes) => ask(question, [{ label: "Cancel", value: false }, { label: yes, value: true, kind: "bad" }]);

function drawScores() {
  if (!game) return $("scores").replaceChildren();
  const r = game.status === "rounds" ? game.round : null;
  // Lit: the team playing the board, or the one that buzzed on the face-off.
  const lit = r && r.phase !== "over" ? (r.phase === "steal" ? other(r.control) : r.control ?? r.faceoff_winner ?? r.answering) : null;
  $("scores").style.setProperty("--teams", 2);
  $("scores").replaceChildren(
    gameLogo("Household", "Quarrel!"),
    ...game.teams.map((t) =>
      h("div", { class: `jp-score ${teamClass(t.team)}${lit === t.team ? " lit" : ""}` },
        h("div", { class: "jp-score-name" }, t.name),
        h("div", { class: "jp-score-value" }, t.score.toLocaleString()))),
  );
}

function viewKey() {
  return JSON.stringify(game);
}

function draw() {
  drawScores();
  const key = viewKey();
  if (key === drawnKey) return;
  drawnKey = key;
  noteStep();

  if (!game) return drawStart();
  if (game.status === "setup") return drawSetup();
  if (game.status === "rounds") return drawRound();
  return drawWinner();
}

function drawStart() {
  $("main").replaceChildren(
    h("div", { class: "jp-center" },
      h("h1", { class: "jp-big-title jp-logo-name" }, "Household", h("br"), "Quarrel!"),
      h("p", { class: "jp-muted big" }, "Two teams. Guess what most people said."),
      button("New game", () => act("new"), { padDefault: true })));
  $("controls").replaceChildren();
}

function drawSetup() {
  const nameBox = (t) =>
    h("div", { class: `jp-name-box ${teamClass(t.team)}` },
      h("span", { class: "jp-team-number" }, t.team),
      h("input", {
        value: t.name, maxlength: 16, "aria-label": `Team ${t.team} name`,
        onfocus: (e) => e.target.select(),
        onchange: async (e) => {
          if (!(await act("rename_team", { team: t.team, name: e.target.value }))) e.target.value = t.name;
        },
        onkeydown: (e) => e.key === "Enter" && e.target.blur(),
      }),
      phoneBadge(t.team));
  $("main").replaceChildren(
    h("div", { class: "jp-setup" },
      h("div", { class: "jp-setup-cats sv-rules" },
        h("div", { class: "jp-label" }, "How it goes"),
        h("ol", {},
          h("li", {}, "Face-off: one player from each team. First to buzz answers; the #1 answer wins it, or the other player tries to beat it."),
          h("li", {}, "The winner plays or passes. Guess one at a time; three strikes and the other team gets one guess to steal the bank."),
          h("li", {}, "The last two rounds count double, then triple."),
          h("li", {}, "Tied at the end? Sudden death: one face-off, and only the #1 answer counts.")),
        h("div", { class: "jp-difficulty" },
          h("div", { class: "jp-label" }, "Rounds"),
          h("div", { class: "jp-seg" },
            ...game.round_choices.map((n) =>
              h("button", { class: n === game.rounds ? "on" : "", onclick: () => n !== game.rounds && act("rounds", { rounds: n }) },
                h("b", {}, n))))),
        h("div", { class: "sv-join-bottom" },
          joinBox("survey-buzz", "Players", "Phone buzzers", "survey_buzz_url",
            "Scan and pick your team. The two players at the face-off can buzz from their phones."))),
      h("div", { class: "jp-setup-side" },
        h("div", { class: "jp-teams" },
          h("div", { class: "jp-label" }, "Teams"),
          h("div", { class: "jp-names" }, ...game.teams.map(nameBox))),
        h("div", { class: "sv-join-bottom" }, joinBox("card", "Judge only", "Judge's card: every answer", "card_url",
          "Players, don't scan this one: it shows the answers.", "judge")))));
  $("controls").replaceChildren(h("div", { class: "spacer" }), button("Start the game", () => act("start"), { padDefault: true }));
}

// A QR code and address for a phone page: the players' buzzers, or the judge's
// card. The judge's one (kind "judge") is framed in gold so nobody scans the wrong code.
function joinBox(to, title, label, infoKey, note, kind = "") {
  const url = h("div", { class: "jp-buzz-url" }, "");
  fetch("/api/info", { cache: "no-store" }).then((r) => r.json())
    // The whole address, http:// included: typed in without it, some phone
    // browsers (Samsung Internet) try https:// and can't connect.
    .then((info) => { url.textContent = info[infoKey]; }).catch(() => {});
  return h("div", { class: `jp-buzz-join sv-join ${kind}` },
    h("div", { class: "qr" }, h("img", { src: `/qr.svg?to=${to}`, alt: `QR code: ${title}, ${label}` })),
    h("div", {},
      h("div", { class: "sv-join-title" }, title),
      h("div", { class: "jp-label" }, label), url, h("p", { class: "jp-muted" }, note)));
}

function tile(a) {
  const col = a.rank <= BOARD_SLOTS / 2 ? 1 : 2;
  const row = ((a.rank - 1) % (BOARD_SLOTS / 2)) + 1;
  const style = `grid-column:${col};grid-row:${row}`;
  if (a.up) {
    return h("div", { class: `sv-tile up${a.scored ? "" : " unscored"}${flipping.has(a.rank) ? " flip" : ""}`, style },
      h("span", { class: "sv-tile-text" }, a.text), h("span", { class: "sv-tile-points" }, a.points));
  }
  // A hidden answer: its number. The judge can press it to put that answer up.
  return h("button", { class: "sv-tile hidden", style, onclick: () => act("reveal", { rank: a.rank }) },
    h("span", { class: "sv-tile-rank" }, a.rank));
}

function emptyTiles(count) {
  const out = [];
  for (let rank = count + 1; rank <= BOARD_SLOTS; rank++) {
    const col = rank <= BOARD_SLOTS / 2 ? 1 : 2;
    const row = ((rank - 1) % (BOARD_SLOTS / 2)) + 1;
    out.push(h("div", { class: "sv-tile empty", style: `grid-column:${col};grid-row:${row}` }));
  }
  return out;
}

// The status line under the board: what just happened (big) and, for anyone who
// hasn't seen the show, what happens next (small).
function roundStatus(r) {
  const status = (team, big, hint) =>
    h("div", { class: team ? `jp-status buzzed ${teamClass(team)}` : "jp-status open" }, big, h("small", {}, hint));
  const other_ = (team) => teamName(other(team));
  if (r.phase === "faceoff" && r.sudden_death) {
    if (!r.answering) return status(null, "Sudden death!", "One player from each team. First to buzz answers, and only the #1 answer wins the game.");
    if (!r.second_answer) return status(r.answering, `${teamName(r.answering)} buzzed!`, `Say your answer. Only the #1 answer wins; anything else and ${other_(r.answering)} gets a go.`);
    return status(r.answering, `${teamName(r.answering)}: your turn`, "Only the #1 answer wins the game.");
  }
  if (r.phase === "faceoff") {
    const extra = MULTIPLIER_NAMES[r.multiplier] ? ` ${MULTIPLIER_NAMES[r.multiplier]} this round!` : "";
    if (!r.answering) {
      return status(null, "Face-off!", `One player from each team. First to buzz answers; the #1 answer wins the face-off outright.${extra}`);
    }
    if (!r.second_answer) {
      return status(r.answering, `${teamName(r.answering)} buzzed!`, `Say your answer. If it's not #1, ${other_(r.answering)} gets a chance to beat it.`);
    }
    if (r.to_beat) {
      return status(r.answering, `${teamName(r.answering)}: beat it!`, `An answer worth more than #${r.to_beat} wins the face-off. Anything else and ${other_(r.answering)} wins it.`);
    }
    return status(r.answering, `${teamName(r.answering)}: your turn`, `${other_(r.answering)} missed, so any answer on the board wins the face-off.`);
  }
  if (r.phase === "choose") {
    return status(r.faceoff_winner, `${teamName(r.faceoff_winner)} wins the face-off!`,
      `${teamName(r.faceoff_winner)} decides: play the board for the points, or pass it and make ${other_(r.faceoff_winner)} play.`);
  }
  if (r.phase === "play") {
    const left = r.strikes_to_steal - r.strikes;
    const warning = r.strikes === 0 ? `${r.strikes_to_steal} wrong guesses and ${other_(r.control)} can steal the points.`
      : left === 1 ? `One more wrong guess and ${other_(r.control)} can steal the points!`
      : `${left} more wrong guesses and ${other_(r.control)} can steal the points.`;
    return status(r.control, `${teamName(r.control)} playing`, `Take turns guessing, one player at a time. Find every answer to win the round. ${warning}`);
  }
  if (r.phase === "steal") {
    return status(other(r.control), `${other_(r.control)}: steal it!`,
      `Huddle up and agree on ONE answer. If it's on the board, ${other_(r.control)} takes all ${r.pot} points; if not, ${teamName(r.control)} keeps them.`);
  }
  const winner = teamName(r.winner), loser = other_(r.winner);
  if (r.stolen) return status(r.winner, `${winner} stole it!`, `${winner} takes all ${r.pot} points from ${loser}.`);
  if (r.steal_missed) return status(r.winner, `${winner} keeps it`, `${loser} missed the steal, so ${winner} keeps all ${r.pot} points.`);
  if (r.sudden_death) return status(r.winner, `${winner} takes it`, `${winner} got the #1 answer: ${r.pot} points.`);
  return status(r.winner, `${winner} takes it`, `${winner} found every answer: ${r.pot} points.`);
}

function drawRound() {
  const r = game.round;
  const strikes = r.phase === "play" || r.phase === "steal" ? r.strikes : 0;
  $("main").replaceChildren(
    h("div", { class: "sv-round" },
      h("div", { class: "sv-head" },
        h("span", {}, r.sudden_death ? "Sudden death" : `Round ${r.number} of ${r.of}`),
        MULTIPLIER_NAMES[r.multiplier] ? h("span", { class: "sv-mult" }, MULTIPLIER_NAMES[r.multiplier]) : null),
      h("div", { class: `sv-question${r.question.length > 70 ? " long" : ""}` }, r.question),
      h("div", { class: "sv-middle" },
        h("div", { class: "sv-board" }, ...r.answers.map(tile), ...emptyTiles(r.answers.length)),
        h("div", { class: "sv-side" },
          h("div", { class: "sv-bank" },
            h("div", { class: "jp-label" }, r.multiplier > 1 ? `Bank × ${r.multiplier}` : "Bank"),
            h("div", { class: "sv-bank-value" }, r.pot)),
          r.sudden_death ? null : h("div", { class: "sv-strikes" },
            ...Array.from({ length: r.strikes_to_steal }, (_, i) => h("span", { class: i < strikes ? "on" : "" }, "✕"))))),
      roundStatus(r)));
  flipping = new Set();

  const undo = button("Undo", () => act("undo"), { key: KEYS.undo, kind: "ghost", disabled: !game.can_undo });
  const controls = [undo];
  if (r.phase === "faceoff" && !r.answering) {
    // No buzzers? The judge says who was first.
    if (r.can_swap) controls.push(button("Swap question", () => act("swap"), { kind: "ghost" }));
    controls.push(h("div", { class: "jp-hint" }, "Read the question; first to buzz answers"), h("div", { class: "spacer" }),
      ...game.teams.map((t) => button(`${t.name} first`, () => act("buzz", { team: t.team }), { kind: "ghost" })));
  } else if (r.phase === "faceoff" && r.sudden_death) {
    controls.push(h("div", { class: "jp-hint" }, `${teamName(r.answering)} said the #1 answer? Put it up from the judge's card`), h("div", { class: "spacer" }),
      button("Not #1 ✕", () => act("strike"), { key: KEYS.strike, kind: "bad", padDefault: true }));
  } else if (r.phase === "faceoff") {
    controls.push(h("div", { class: "jp-hint" }, `${teamName(r.answering)}'s answer: put it up from the judge's card`), h("div", { class: "spacer" }),
      button("Not on the board ✕", () => act("strike"), { key: KEYS.strike, kind: "bad", padDefault: true }));
  } else if (r.phase === "choose") {
    const win = r.faceoff_winner;
    controls.push(h("div", { class: "spacer" }),
      button(`Pass to ${teamName(other(win))}`, () => act("control", { team: other(win) }), { kind: "ghost" }),
      button(`${teamName(win)} plays`, () => act("control", { team: win }), { padDefault: true }));
  } else if (r.phase === "play") {
    controls.push(h("div", { class: "jp-hint" }, "Right answer: put it up from the card"), h("div", { class: "spacer" }),
      button("Strike ✕", () => act("strike"), { key: KEYS.strike, kind: "bad", padDefault: true }));
  } else if (r.phase === "steal") {
    controls.push(h("div", { class: "jp-hint" }, "On the board? Put it up from the card"), h("div", { class: "spacer" }),
      button("Steal missed ✕", () => act("strike"), { key: KEYS.strike, kind: "bad", padDefault: true }));
  } else {
    const hidden = r.answers.some((a) => !a.up);
    const last = r.sudden_death || r.number >= r.of;   // sudden death can come early (End the game here)
    if (hidden) controls.push(button("Show the rest", () => act("reveal_rest"), { kind: "ghost" }));
    if (!last) {
      controls.push(button("End the game here", async () => (await sure("End the game after this round?", "End it")) && act("finish"),
        { kind: "ghost" }));
    }
    controls.push(h("div", { class: "spacer" }),
      button(last ? "Final scores" : "Next round", () => act("next"), { padDefault: true }));
  }
  $("controls").replaceChildren(...controls);
}

function drawWinner() {
  const winners = game.teams.filter((t) => game.winners.includes(t.team));
  $("main").replaceChildren(
    winnerScreen(winners, "Household Quarrel champions", game.teams.map((t) => `${t.name} ${t.score}`).join(" · ")));
  $("controls").replaceChildren(
    button("Undo", async () => (await sure("Undo? This goes back to the last round.", "Undo it")) && act("undo"),
      { kind: "ghost", disabled: !game.can_undo }),
    button("Play again", async () => {
      if (await sure("Start a new game? These scores go away.", "New game")) {
        if (await act("new")) showTitle(TITLE);
      }
    }, { padDefault: true }),
  );
}

// Sounds and takeovers on changes -------------------------------------------------

function playChanges(before, after) {
  if (!before || !after || before.id !== after.id) return;
  if (before.status === "setup" && after.status === "rounds") return sounds.gameStart();
  if (before.status === "rounds" && after.status === "done") {
    const winners = after.teams.filter((t) => after.winners.includes(t.team));
    sounds.champion();
    return fx.champion(winners.length === 1 ? winners[0].team : null, winners.map((t) => t.name).join(" & "));
  }
  if (after.round?.sudden_death && !before.round?.sudden_death) {
    sounds.final();
    return fx.final("Sudden", "Death!");
  }
  if (after.status === "rounds") roundChanges(before.round, after.round, after);
}

function roundChanges(was, now, after) {
  if (!was || !now || was.number !== now.number) return;
  const newlyUp = now.answers.filter((a) => a.up && !was.answers.find((b) => b.rank === a.rank)?.up);
  for (const a of newlyUp) flipping.add(a.rank);
  if (now.faceoff_misses < was.faceoff_misses) return;   // an undo, not a new buzz
  if (now.buzzed && !was.buzzed) {
    sounds.buzz(now.buzzed);
    return fx.buzz(now.buzzed, teamName(now.buzzed));
  }
  if (now.phase === "over" && was.phase !== "over" && now.winner) {
    const team = after.teams.find((t) => t.team === now.winner);
    if (now.steal_missed) sounds.strike();
    else sounds.ding();
    setTimeout(() => sounds.rightAnswer(now.stolen), now.steal_missed ? 700 : 300);
    return fx.right(team.team, team.name, `${now.pot.toLocaleString()} points`, 1, now.stolen ? "Stolen!" : now.steal_missed ? "Safe!" : null);
  }
  const struck = now.strikes > was.strikes || now.faceoff_misses > was.faceoff_misses;
  if (struck) {
    sounds.strike();
    return fx.strike(now.phase === "faceoff" ? 1 : now.strikes);
  }
  if (newlyUp.length) sounds.ding();
}

// Keys -------------------------------------------------------------------------

document.addEventListener("keydown", (e) => {
  if (e.target.closest("input, textarea") || e.metaKey || e.ctrlKey || e.altKey || !game || dialogOpen()) return;
  const k = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  const r = game.status === "rounds" ? game.round : null;
  if ((k === "1" || k === "2") && r?.phase === "faceoff" && !r.answering) {
    e.preventDefault();
    return act("buzz", { team: Number(k) });
  }
  if (k === KEYS.strike && r && r.phase !== "over" && r.phase !== "choose" && !(r.phase === "faceoff" && !r.answering)) {
    e.preventDefault();
    return justMoved() || act("strike");
  }
  if (k === KEYS.undo && game.can_undo && game.status !== "done") {
    e.preventDefault();
    return act("undo");
  }
});

// Live updates -----------------------------------------------------------------

const live = new Live({
  onMessage: (msg) => {
    if (msg.type === "pads") return setServerPads(msg.pads);
    if (msg.type === "phones") {
      // Someone picked a team on their phone buzzer: say so while setting up.
      const joined = phonesChanged(msg, "survey");
      if (game?.status === "setup") for (const t of joined) showToast(`A phone joined ${teamName(t)}`);
      return;
    }
    if (msg.type !== "state") return;
    const before = game;
    game = msg.state.survey;
    playChanges(before, game);
    draw();
  },
  onStatus: (status) => $("banner").classList.toggle("show", status === "offline"),
});
live.start();
showTitle(TITLE);

// Game controllers ---------------------------------------------------------------

let canQuit = false;
fetch("/api/info", { cache: "no-store" }).then((r) => r.json()).then((info) => { canQuit = info.can_quit; }).catch(() => {});

setupGamepads({
  teams: () => game?.teams || [],
  teamSlots: 2,
  onBuzz: (team) => {
    const r = game?.status === "rounds" ? game.round : null;
    if (r?.phase === "faceoff" && !r.answering) act("buzz", { team });
  },
  onRoles: () => {},
  onNewGame: async () => {
    if (await act("new")) showTitle(TITLE);
  },
  canQuit: () => canQuit,
  onQuit: async () => {
    showToast("Closing Game Master…", 10000);
    await fetch("/api/quit", { method: "POST" }).catch(() => {});
  },
});
