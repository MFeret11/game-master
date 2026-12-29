// Household Quarrel on the TV (gamemaster/survey.py): only the show. The judge runs
// the game from their phone (judge.js, judge_survey.js); the teams buzz the face-offs
// with their phones (buzz.js), or controllers (gamepad.js).
//
// The TV never gets the question or an answer before it's up: the server leaves the
// words out. The judge reads the question aloud, then shows it.
//
// Keys:  1, 2 = that team buzzes

import { Live, h } from "/static/live.js";
import * as fx from "/static/fx.js";
import { setupGamepads, setServerPads, closeLobby, gameStarts, pickTeams, refreshPicker, rememberTeams } from "/static/gamepad.js";
import { dialogOpen } from "/static/ask.js";
import { showTitle, dismissTitle, TITLES } from "/static/title.js";
import { phoneBadge, phonesChanged, judgeCard, playersCard, judgeNeeded, judgeOn } from "/static/phones.js";
import { sounds } from "/static/sounds.js";
import { gameLogo, winnerScreen } from "/static/brand.js";
import { backToNight, followNight, fromNight, NIGHT_TITLE_MS } from "/static/from_night.js";

const $ = (id) => document.getElementById(id);
const TITLE = TITLES.quarrel;
const BOARD_SLOTS = 8;            // two columns of four, like survey.MAX_ANSWERS
const MULTIPLIER_NAMES = { 2: "Double points", 3: "Triple points", 4: "Quadruple points" };

/** @type {import("/static/types").Survey} */
let game = null;        // the latest Household Quarrel view from the server
let drawnKey = "";
let flipping = new Set();   // ranks that just went up, so their tiles flip over

// Server calls -----------------------------------------------------------------

// The TV only sends the controllers' buzzes, and a new game.
async function act(action, extra = {}) {
  try {
    await fetch("/api/survey", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, ...extra }),
    });
  } catch {
    showToast("Can't reach the server.");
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

function drawScores() {
  if (!game) return $("scores").replaceChildren();
  const r = game.status === "rounds" ? game.round : null;
  // Lit: the team playing the board, or the one that buzzed on the face-off.
  const lit = r && r.phase !== "over" ? (r.phase === "steal" ? other(r.control) : r.control ?? r.faceoff_winner ?? r.answering) : null;
  $("scores").style.setProperty("--teams", "2");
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

  judgeNeeded({ rounds: "playing", done: "over" }[game?.status] ?? null);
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
      judgeCard()));
}

function drawSetup() {
  $("main").replaceChildren(
    h("div", { class: "jp-setup" },
      h("div", { class: "jp-setup-cats sv-rules" },
        h("div", { class: "jp-label" }, `How it goes · ${game.rounds} rounds`),
        h("ol", {},
          h("li", {}, "Face-off: one player from each team. First to buzz answers; the #1 answer wins it, or the other player tries to beat it."),
          h("li", {}, "The winner plays or passes. Guess one at a time; three strikes and the other team gets one guess to steal the bank."),
          h("li", {}, `The last two rounds count double, then ${game.finale === 4 ? "quadruple" : "triple"}.`),
          h("li", {}, "Tied at the end? Sudden death: one face-off, and only the #1 answer counts."))),
      h("div", { class: "jp-setup-side" },
        playersCard(),
        judgeCard(),
        h("div", { class: "jp-names" }, ...game.teams.map((t) =>
          h("div", { class: `jp-name-box ${teamClass(t.team)}` },
            h("span", { class: "jp-team-number" }, t.team), h("b", {}, t.name), phoneBadge(t.team)))))));
}

function tile(a) {
  const col = a.rank <= BOARD_SLOTS / 2 ? 1 : 2;
  const row = ((a.rank - 1) % (BOARD_SLOTS / 2)) + 1;
  const style = `grid-column:${col};grid-row:${row}`;
  if (a.up) {
    return h("div", { class: `sv-tile up${a.scored ? "" : " unscored"}${flipping.has(a.rank) ? " flip" : ""}`, style },
      h("span", { class: "sv-tile-text" }, a.text), h("span", { class: "sv-tile-points" }, a.points));
  }
  return h("div", { class: "sv-tile hidden", style },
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
/** @param {import("/static/types").Round} r */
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
      r.question_shown
        ? h("div", { class: `sv-question${r.question.length > 70 ? " long" : ""}` }, r.question)
        : h("div", { class: "sv-question unread" }, "Listen for the question…"),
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
}

function drawWinner() {
  const winners = game.teams.filter((t) => game.winners.includes(t.team));
  $("main").replaceChildren(
    winnerScreen(winners, "Household Quarrel champions", game.teams.map((t) => `${t.name} ${t.score}`).join(" · ")));
}

// Sounds and takeovers on changes -------------------------------------------------

/** @param {import("/static/types").Survey} before  @param {import("/static/types").Survey} after */
function playChanges(before, after) {
  if (!before || !after || before.id !== after.id) return;
  if (before.status === "setup" && after.status === "rounds") return sounds.gameStart();
  if (before.status === "rounds" && after.status === "done") {
    const winners = after.teams.filter((t) => after.winners.includes(t.team));
    sounds.champion();
    return fx.champion(winners);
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
  if (e.metaKey || e.ctrlKey || e.altKey || dialogOpen()) return;
  if (e.key === "1" || e.key === "2") buzz(Number(e.key));
});

function buzz(team) {
  const r = game?.status === "rounds" ? game.round : null;
  if (r?.phase === "faceoff" && !r.answering) act("buzz", { team });
}

// Live updates -----------------------------------------------------------------

// No game yet: set one up with the usual settings, so the teams can join (phones or
// controllers) before the judge does. The judge can still change everything, and starts it.
let settingUp = false;
async function setUpFirstGame() {
  if (settingUp) return;
  settingUp = true;
  await act("new");
  settingUp = false;
}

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
    followNight(msg.state, "survey", live);
    const before = game;
    game = msg.state.survey;
    if (!game) setUpFirstGame();
    // The judge moved on: the title screen and the team picker step aside.
    if (before && game?.status !== before.status) {
      dismissTitle();
      if (before.status === "setup" && playing()) gameStarts();
      else if (game?.status !== "setup") closeLobby();
    }
    playChanges(before, game);
    draw();
    if (before && game?.status === "setup" && before.id !== game.id && before.status === "done") showTitle(TITLE);
    if (before && game?.status === "setup" && before.id !== game.id) pickTeams();
    refreshPicker();
    if (playing()) rememberTeams();
  },
  onStatus: (status) => $("banner").classList.toggle("show", status === "offline"),
});
live.start();
showTitle(TITLE);
if (fromNight) setTimeout(dismissTitle, NIGHT_TITLE_MS);

// Game controllers ---------------------------------------------------------------

let canQuit = false;
fetch("/api/info", { cache: "no-store" }).then((r) => r.json()).then((info) => { canQuit = info.can_quit; }).catch(() => {});

const playing = () => game?.status === "rounds";
setupGamepads({
  game: "survey",
  teams: () => game?.teams || [],
  playing,
  started: () => Boolean(game) && game.status !== "setup",
  onNewGame: () => act("new"),
  teamSlots: 2,
  joinCodes: () => [playersCard(), judgeCard()],
  onBuzz: buzz,
  onTeams: () => {},
  judgeOn,
  onChangeJudge: () => live.send({ type: "change_judge" }),
  canQuit: () => canQuit || fromNight,
  onQuit: async () => {
    if (fromNight) return backToNight();
    showToast("Closing Game Master…", 10000);
    await fetch("/api/quit", { method: "POST" }).catch(() => {});
  },
});
