// What the judge's phone shows at each step of Household Quarrel (see judge.js for
// the layout, gamemaster/survey for the steps).

import { h } from "/static/shared/live.js";

export const points = (n) => n.toLocaleString();
export const FIX_STEP = 5;

// Said to the room before the first question, for players who don't know the game.
const rulesFor = (game) => [
  "We asked about 100 people a question. You guess what most of them said.",
  "Each round starts with a face-off: one player from each team, first to buzz answers. The more popular answer wins.",
  "The winners play the board, or pass it. Take turns, one guess each.",
  "Three wrong guesses and the other team gets one guess to steal all the points.",
  `The last two rounds are worth double, then ${game.finale === 4 ? "quadruple" : "triple"}.`,
];

let picked = null;         // the answer tapped, not on the TV yet: { key, rank }
let explaining = false;    // setup is done: the rules are on the phone, ready to read out

/** @param {import("/static/shared/types").Survey} game */
export function screen(game, card, kit) {
  const { act, button } = kit;
  if (!game) return { cue: "Ready to host?", actions: [button("New game", () => act("new"))] };
  const name = (team) => game.teams.find((t) => t.team === team)?.name ?? "";
  if (game.status !== "setup") explaining = false;
  if (game.status === "setup") return explaining ? rules(game, kit) : setup(game, kit);
  if (game.status === "done") {
    return { cue: `${game.winners.map(name).join(" and ")} ${game.winners.length > 1 ? "tie" : "wins"}!`,
      body: [h("p", { class: "host-note" }, "The trophy is on the TV.")],
      actions: [button("Play again", () => kit.newGame(game, "Start a new game?"))] };
  }
  if (card?.kind !== "round") return { cue: "One moment…" };
  const r = card.round;
  const last = r.sudden_death || r.number >= r.of;
  return { ...round(game, r, last, kit, name), more: [
    r.can_swap ? { label: "Use a different question", run: () => act("swap") } : null,
    r.phase === "over" && !last ? { label: "End the game here", run: () => act("finish") } : null,
    { label: "Start over with a new game", kind: "bad",
      run: () => kit.newGame(game, "Start over?") },
  ] };
}

/** @param {import("/static/shared/types").Survey} game */
function rules(game, { act, button, redraw }) {
  return {
    cue: "Tell them how it works",
    body: [h("ol", { class: "host-rules" }, ...rulesFor(game).map((line) => h("li", {}, line))),
      h("button", { class: "host-add", onclick: () => { explaining = false; redraw(); } }, "Back to setup")],
    actions: [button("Start the game", () => act("start"))],
  };
}

/** @param {import("/static/shared/types").Survey} game */
function setup(game, { act, button, rename, redraw }) {
  return {
    cue: "Set up the game",
    body: [
      h("h2", {}, "Teams"),
      ...game.teams.map((t) => h("div", { class: `host-row team-${t.team}` }, h("b", { class: "host-dot" }, t.team),
        h("span", {}, t.name), h("button", { onclick: () => rename(t) }, "Rename"))),
      h("h2", {}, "Rounds"),
      h("div", { class: "host-choice" }, ...game.round_choices.map((n) =>
        h("button", { class: n === game.rounds ? "on" : "", onclick: () => n !== game.rounds && act("rounds", { rounds: n }) }, n))),
    ],
    actions: [button("Teams are ready", () => { explaining = true; redraw(); })],
  };
}

/** @param {import("/static/shared/types").Survey} game  @param {import("/static/shared/types").Round} r */
function round(game, r, last, { act, button, teams, waiting, redraw, LONG_HOLD_MS }, name) {
  const other = (team) => 3 - team;
  const worth = { 2: "double", 3: "triple", 4: "quadruple" }[r.multiplier];
  const label = `${r.sudden_death ? "Sudden death" : `Round ${r.number} of ${r.of}`}${worth ? ` · ${worth} points` : ""}`;
  // Answers can be tapped while someone is answering, and after the round (shown for no points).
  const answering = (r.phase === "faceoff" && r.answering) || ["play", "steal", "over"].includes(r.phase);
  // Two taps, so a slip never shows the room the wrong answer: pick it here, put it up below.
  // The pick is for this moment only: who's answering, and what's already up.
  const key = JSON.stringify([game.id, r.number, r.phase, r.answering, r.strikes, r.answers.map((a) => a.up)]);
  const choice = picked?.key === key ? r.answers.find((a) => a.rank === picked.rank) : null;
  const answers = h("div", { class: "host-answers" }, ...r.answers.map((a) =>
    h("button", { class: a.up ? "up" : a === choice ? "on" : "", disabled: a.up || !answering,
      onclick: () => { picked = { key, rank: a.rank }; redraw(); } },
      h("b", {}, a.rank), h("span", {}, a.text), h("i", {}, a.points))));
  const question = h("div", { class: "host-read" }, h("small", {}, label), r.question);
  const body = [question, answers];
  const putUp = choice ? button(`Show #${choice.rank}`, () => act("reveal", { rank: choice.rank }), "good", choice.text) : waiting("Tap what they said");
  const miss = (text, small) => button(`✗ ${text}`, () => act("strike"), "bad", small);

  if (r.phase === "faceoff" && !r.answering) {
    return {
      cue: r.question_shown ? "Waiting for a buzz" : "Face-off! Read it out loud",
      say: r.question_shown ? "Buzz in!"
        : `One player from each team, buzzers ready.${r.sudden_death ? " Only the number one answer wins!" : worth ? ` This round is worth ${worth}!` : ""}`,
      body: [question, h("p", { class: "host-note" }, "Buzzer didn't work? Tap who was first:"),
        teams(game.teams, (team) => act("buzz", { team })), answers],
      actions: [r.question_shown ? waiting("Teams tap their phones") : button("Show it on the TV", () => act("show_question"))],
    };
  }
  if (r.phase === "faceoff") {
    const team = name(r.answering);
    const cue = r.sudden_death ? `${team}: is it #1?`
      : !r.second_answer ? `${team} buzzed in`
      : r.to_beat ? `${team}: can they beat #${r.to_beat}?` : `${team}: any answer up there wins`;
    const say = r.second_answer ? `${team}, what do you say?` : `${team}, your answer?`;
    return { cue, say, team: r.answering, hold: r.second_answer ? LONG_HOLD_MS : 0,
      body: r.question_shown ? body : [question, h("button", { class: "host-add", onclick: () => act("show_question") }, "Show the question on the TV"), answers],
      actions: [miss(r.sudden_death ? "Not #1" : "Not up there"), putUp] };
  }
  if (r.phase === "choose") {
    const win = r.faceoff_winner;
    return { cue: `${name(win)} won it. Play or pass?`, team: win, body, hold: LONG_HOLD_MS,
      say: `${name(win)}, play the board, or pass it to ${name(other(win))}?`,
      actions: [button("Pass", () => act("control", { team: other(win) }), "ghost", `${name(other(win))} plays`),
        button("Play", () => act("control", { team: win }), "", `${name(win)} plays`)] };
  }
  if (r.phase === "play") {
    const left = r.strikes_to_steal - r.strikes;
    return { cue: `${name(r.control)} plays: next guess`, team: r.control, body,
      say: `${left === 1 ? "Careful, one more miss and they can steal! " : ""}Next player, name one.`,
      actions: [miss("Strike", `${r.strikes + 1} of ${r.strikes_to_steal}`), putUp] };
  }
  if (r.phase === "steal") {
    const thief = other(r.control);
    return { cue: `${name(thief)} can steal: one guess`, team: thief, body,
      say: `${name(thief)}, talk it over. One guess for ${r.pot} points.`,
      hold: LONG_HOLD_MS,   // this button is right where the third strike was
      actions: [miss("Missed", `${name(r.control)} keeps ${r.pot}`), putUp] };
  }
  const hidden = r.answers.some((a) => !a.up);
  const next = button(last ? "Final scores" : "Next round", () => act("next"), hidden ? "ghost" : "");
  return { cue: `${name(r.winner)} ${r.stolen ? "stole" : "won"} ${r.pot} points`, team: r.winner, body, hold: LONG_HOLD_MS,
    say: hidden ? "Let's see what else was up there." : null,
    actions: [next, !hidden ? null : choice ? putUp : button("Show the rest", () => act("reveal_rest"))] };
}
