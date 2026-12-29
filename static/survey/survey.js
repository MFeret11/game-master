// Household Quarrel on the TV (gamemaster/survey): only the show. The judge runs
// the game from their phone (judge.js, judge_survey.js); the teams buzz the face-offs
// with their phones (buzz.js), or controllers (gamepad.js).
//
// The TV never gets the question or an answer before it's up: the server leaves the
// words out. The judge reads the question aloud, then shows it.
//
// stage.js does what this page and Peril have in common.
//
// Keys:  1, 2 = that team buzzes

import { h, nameSize } from "/static/shared/live.js";
import { sounds } from "/static/shared/sounds.js";
import { gameLogo, winnerScreen } from "/static/gameshow/brand.js";
import * as fx from "/static/gameshow/fx.js";
import { judgeCard, judgeNeeded, phoneBadge, playersCard } from "/static/gameshow/phones.js";
import { act, putOn } from "/static/gameshow/stage.js";
import { TITLES } from "/static/gameshow/title.js";

const $ = (id) => document.getElementById(id);
const BOARD_SLOTS = 8;            // two columns of four, like survey.MAX_ANSWERS
const MULTIPLIER_NAMES = { 2: "Double points", 3: "Triple points", 4: "Quadruple points" };

/** @type {import("/static/shared/types").Survey} */
let game = null;        // the latest Household Quarrel view from the server
let drawnKey = "";
let flipping = new Set();   // ranks that just went up, so their tiles flip over

// Drawing ----------------------------------------------------------------------

const LONG_STATUS = 40;   // letters: a longer line under the board is set smaller, so it stays under it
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
        h("div", { class: `jp-score-name${nameSize(t.name)}` }, t.name),
        h("div", { class: "jp-score-value" }, t.score.toLocaleString()))),
  );
}

function draw() {
  drawScores();
  const key = JSON.stringify(game);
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
            h("span", { class: "jp-team-number" }, t.team), h("b", { class: nameSize(t.name) }, t.name), phoneBadge(t.team)))))));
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
/** @param {import("/static/shared/types").Round} r */
function roundStatus(r) {
  const status = (team, big, hint) =>
    h("div", { class: `${team ? `jp-status buzzed ${teamClass(team)}` : "jp-status open"}${big.length > LONG_STATUS ? " long" : ""}` }, big, h("small", {}, hint));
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

/** @param {import("/static/shared/types").Survey} before  @param {import("/static/shared/types").Survey} after */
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

// Teams --------------------------------------------------------------------------

function buzz(team) {
  const r = game?.status === "rounds" ? game.round : null;
  if (r?.phase === "faceoff" && !r.answering && game.teams.some((t) => t.team === team)) act("buzz", { team });
}

putOn({
  name: "survey",
  title: TITLES.quarrel,
  playing: (now) => now.status === "rounds",
  update(before, now) {
    game = now;
    playChanges(before, now);
    draw();
  },
  buzz,
  teamSlots: 2,
});
