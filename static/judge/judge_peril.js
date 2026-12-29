// What the judge's phone shows at each step of Peril (see judge.js for the layout,
// gamemaster/peril for the steps).

import { h } from "/static/shared/live.js";

export const points = (n) => (n < 0 ? `−$${Math.abs(n).toLocaleString()}` : `$${n.toLocaleString()}`);
const money = points;

// Names, and who each one is for.
const DIFFICULTIES = [["easier", "Easier", "most groups"], ["mixed", "Mixed", "mostly easy"], ["harder", "Harder", "trivia buffs"]];
const WAGER_STEP = 100;
export const FIX_STEP = 100;

// Said to the room before the first clue, for players who don't know the game.
const RULES = [
  "Pick a category and a dollar amount. Harder clues are worth more.",
  "I read the clue. When the TV says “Buzz in”, tap your phone. First one in answers.",
  "Right, you win the money. Wrong, you lose it, and another team can steal.",
  "One team, one answer. You don't have to say “What is”.",
];
const DOUBLE_TROUBLE_RULE = "Two squares hide a Double Trouble: you play alone and bet your own money.";

// The wager being entered: on a Double Trouble (with the team that plays it), or one
// team's paper wager in Final Peril. key says which, so a new one starts fresh.
let entry = { key: "", team: null, amount: 0 };
let changing = false;      // changing which team picks, or who plays a Double Trouble
let square = null;         // the square tapped on the board, not open yet
let explaining = false;    // setup is done: the rules are on the phone, ready to read out

/** @param {import("/static/shared/types").Peril} game */
export function screen(game, card, kit) {
  const { act, button } = kit;
  const newBoard = () => kit.newGame(game, "Start over with a new board?", { difficulty: game.difficulty });
  const end = async () => (await kit.sure("End the game now? The highest score wins.", "End the game")) && act("finish");
  const canEnd = game && !game.clue && ["board", "final"].includes(game.status);
  const more = [canEnd ? { label: "End the game now", run: end } : null, { label: "Start over with a new board", run: newBoard, kind: "bad" }];
  const name = (team) => game?.teams.find((t) => t.team === team)?.name ?? "";

  if (!game) {
    return { cue: "How hard should it be?",
      actions: DIFFICULTIES.map(([value, label, who]) => button(label, () => act("new", { difficulty: value }), value === "easier" ? "" : "ghost", who)) };
  }
  if (game.status !== "setup") explaining = false;
  if (game.status === "setup") return explaining ? rules(game, kit) : setup(game, kit);
  if (game.status === "done") {
    return { cue: `${game.winners.map(name).join(" and ")} ${game.winners.length > 1 ? "tie" : "wins"}!`,
      body: [h("p", { class: "host-note" }, "The trophy is on the TV.")],
      actions: [button("Play again", () => kit.newGame(game, "Start a new game?", { difficulty: game.difficulty }))] };
  }
  if (game.status === "final") return { ...final(game, card, kit, name), more };
  if (!game.clue) return board(game, kit, name, more);
  return { ...clue(game, card, kit, name), more };
}

/** @param {import("/static/shared/types").Peril} game */
function setup(game, { act, button, rename, redraw }) {
  return {
    cue: "Set up the game",
    body: [
      h("h2", {}, "Teams"),
      ...game.teams.map((t) => h("div", { class: `host-row team-${t.team}` },
        h("b", { class: "host-dot" }, t.team),
        h("span", {}, t.name),
        h("button", { onclick: () => rename(t) }, "Rename"),
        game.teams.length > game.min_teams
          ? h("button", { onclick: () => act("remove_team", { team: t.team }), "aria-label": `Remove ${t.name}` }, "✕") : null)),
      game.teams.length < game.max_teams ? h("button", { class: "host-add", onclick: () => act("add_team") }, "+ Add a team") : null,
      h("h2", {}, "Categories"),
      ...game.categories.map((c) => h("div", { class: "host-row" }, h("span", {}, c.name),
        h("button", { onclick: () => act("reroll", { col: c.col }) }, "↻ Swap"))),
      h("h2", {}, "Difficulty (changing it makes a new board)"),
      h("div", { class: "host-choice" }, ...DIFFICULTIES.map(([value, label]) =>
        h("button", { class: value === game.difficulty ? "on" : "",
          onclick: () => value !== game.difficulty && act("difficulty", { difficulty: value }) }, label))),
      h("h2", {}, "Double Troubles (two surprise squares to bet on)"),
      h("div", { class: "host-choice" }, ...[[true, "On"], [false, "Off"]].map(([on, label]) =>
        h("button", { class: on === game.double_troubles ? "on" : "",
          onclick: () => on !== game.double_troubles && act("double_troubles", { on }) }, label))),
    ],
    actions: [button("Teams are ready", () => { explaining = true; redraw(); })],
  };
}

/** @param {import("/static/shared/types").Peril} game */
function rules(game, { act, button, redraw }) {
  return {
    cue: "Tell them how it works",
    body: [h("ol", { class: "host-rules" }, ...RULES.concat(game.double_troubles ? DOUBLE_TROUBLE_RULE : []).map((line) => h("li", {}, line))),
      h("button", { class: "host-add", onclick: () => { explaining = false; redraw(); } }, "Back to setup")],
    actions: [button("Start the game", () => act("start"))],
  };
}

/** @param {import("/static/shared/types").Peril} game */
function board(game, { act, button, sure, teams, waiting, redraw }, name, more) {
  const goFinal = async () => (game.clues_left === 0
    || await sure(`Skip the ${game.clues_left} clues left and go to Final Peril?`, "Go to Final Peril")) && act("final");
  if (game.clues_left === 0) return { cue: "The board is done", actions: [button("Skip it", () => act("finish"), "ghost", "show the winner"), button("Final Peril", goFinal)], more };
  if (!game.next_team || changing) {
    return {
      cue: changing ? "Which team picks?" : "Which team goes first?",
      say: changing ? null : "Who wants to go first?",
      body: [teams(game.teams, async (team) => { if (await act("picker", { team })) { changing = false; redraw(); } }, { picked: game.next_team }),
        changing ? h("button", { class: "host-add", onclick: () => { changing = false; redraw(); } }, "Never mind") : null],
      more: changing ? [] : more,
    };
  }
  const squares = game.categories.flatMap((c) => c.clues.map((q) => ({ ...q, category: c.name })));
  const picked = squares.find((q) => q.id === square && !q.done);
  return {
    cue: `${name(game.next_team)} picks a square`,
    say: `${name(game.next_team)}, pick a category and an amount.`,
    team: game.next_team,
    body: [h("div", { class: "host-board" }, ...game.categories.map((c) =>
      h("div", { class: "host-column" }, h("span", {}, c.name),
        h("div", {}, ...c.clues.map((q) =>
          h("button", { class: q.id === square ? "on" : "", disabled: q.done, onclick: () => { square = q.id; redraw(); } },
            q.done ? "" : money(q.value)))))))],
    // Two taps: a wrong square can be closed again, but not un-seen.
    actions: [picked ? button(`Open ${money(picked.value)}`, () => act("open", { clue_id: picked.id }), "", picked.category)
      : waiting("Tap the square they call")],
    more: [{ label: "A different team picks", run: () => { changing = true; redraw(); } }, { label: "Go to Final Peril", run: goFinal }, ...more],
  };
}

const reading = (small, text) => h("div", { class: "host-read" }, h("small", {}, small), text);
const answer = (text, onTv = false) => h("div", { class: "host-answer" }, h("small", {}, onTv ? "Answer (on the TV)" : "Answer (only you see this)"), text);

/** @param {import("/static/shared/types").Peril} game */
function clue(game, card, kit, name) {
  const { act, button, teams, waiting, left, LONG_HOLD_MS } = kit;
  square = null;
  if (game.clue.phase !== "wager") changing = false;
  const c = game.clue;
  if (c.phase === "wager") return wager(game, kit, name);
  if (card?.id !== c.id) return { cue: "One moment…" };
  const worth = c.double_trouble ? c.wager : c.value;
  const body = [reading(`${c.category} · ${money(worth)}${c.note ? ` · ${c.note}` : ""}`, card.text), answer(card.response, c.phase === "revealed")];

  const skip = h("button", { class: "host-add", onclick: () => act("skip") }, "Needs a picture or makes no sense? Skip it");
  if (c.phase === "reading") {
    return { cue: "Read it out loud", body: [...body, skip], actions: [button("Open the buzzers", () => act("open_buzzers"))] };
  }
  if (c.phase === "open") {
    const up = left(c.buzz_left) <= 0;
    const steal = c.missed.length > 0;
    return { cue: up ? "Nobody buzzed" : steal ? "Steal! Waiting for a buzz" : "Waiting for a buzz", seconds: c.buzz_left,
      say: up ? "Nobody?" : steal ? `Sorry, ${name(c.missed.at(-1))}, that's not it. Who wants to steal?` : "Buzz in if you know it!",
      body: [...body, h("p", { class: "host-note" }, "Buzzer didn't work? Tap who was first:"),
        teams(game.teams, (team) => act("judge_buzz", { team }), { off: c.missed }),
        up ? null : h("button", { class: "host-add", onclick: () => act("reveal") }, "Everyone's stumped? Show the answer")],
      // Not in the spot of "Open the buzzers" while the clock runs: a second tap there would give it away.
      actions: up ? [button("More time", () => act("open_buzzers"), "ghost"), button("Show the answer", () => act("reveal"))]
        : [waiting("Teams tap their phones")] };
  }
  if (c.phase === "buzzed") {
    const steal = !c.double_trouble && game.teams.some((t) => t.team !== c.buzzed && !c.missed.includes(t.team));
    return { cue: c.double_trouble ? `Read it out. Only ${name(c.buzzed)} answers` : `${name(c.buzzed)} answers`,
      say: c.double_trouble ? null : `${name(c.buzzed)}, what's your answer?`,
      team: c.buzzed, seconds: c.answer_left, body: c.double_trouble ? [...body, skip] : body,
      actions: [
        button("✗ Wrong", () => act("judge", { right: false }), "bad", `−${money(worth)}${steal ? ", others can steal" : ""}`),
        button("✓ Right", () => act("judge", { right: true }), "good", `+${money(worth)}`)] };
  }
  return { cue: c.winner ? `${name(c.winner)} got it` : "Nobody got it", team: c.winner, body, hold: LONG_HOLD_MS,
    say: c.winner ? `That's right! ${money(worth)} for ${name(c.winner)}.` : `It was ${card.response}.`,
    actions: [button("Back to the board", () => act("board"))] };
}

/** @param {import("/static/shared/types").Peril} game */
function wager(game, { act, button, teams, redraw, amount, waiting }, name) {
  const c = game.clue;
  if (entry.key !== `dd${c.id}`) entry = { key: `dd${c.id}`, team: c.suggested_team, amount: c.value };
  const limit = c.wager_limits.find((w) => w.team === entry.team);
  const pick = (team) => {
    changing = false;
    entry.team = team;
    entry.amount = Math.min(entry.amount, c.wager_limits.find((w) => w.team === team).max);
    redraw();
  };
  return {
    cue: limit && !changing ? `Double Trouble for ${name(entry.team)}! Get their wager` : "Double Trouble! Who picked it?",
    say: limit ? `${name(entry.team)}, only you play this one. How much will you bet, up to ${money(limit.max)}?` : null,
    team: entry.team,
    body: [
      limit && !changing ? null : teams(game.teams, pick, { picked: entry.team }),
      ...(limit && !changing ? amount(entry, { min: limit.min, max: limit.max, step: WAGER_STEP,
        shortcuts: [[`Square: ${money(c.value)}`, c.value], [`All in: ${money(limit.max)}`, limit.max]] }) : []),
      limit && !changing ? h("button", { class: "host-add", onclick: () => { changing = true; redraw(); } }, `Not ${name(entry.team)}? Change the team`) : null,
    ],
    actions: [limit && !changing ? button("Show the clue", () => act("dd_wager", { team: entry.team, wager: entry.amount }), "", `${name(entry.team)} bets ${money(entry.amount)}`)
      : waiting("Tap the team first")],
  };
}

/** @param {import("/static/shared/types").Peril} game */
function final(game, card, { act, button, amount, LONG_HOLD_MS }, name) {
  const f = game.final;
  if (f.phase === "category") {
    return { cue: "Read the category. Everyone writes a wager",
      say: "Last clue, and every team plays. Secretly write down how much you'll bet, up to what you have.",
      body: [reading("Final Peril category", f.category),
        ...game.teams.map((t) => h("div", { class: `host-row team-${t.team}` }, h("b", { class: "host-dot" }, t.team),
          h("span", {}, t.name), h("span", {}, `up to ${money(t.max_wager)}`)))],
      actions: [button("Wagers are in, show the clue", () => act("final_clue"))] };
  }
  const body = card ? [reading(f.category, card.text), answer(card.response)] : [];
  if (f.phase === "clue") {
    return { cue: "Read it out. Everyone writes an answer", seconds: f.seconds_left, body, hold: LONG_HOLD_MS,
      actions: [button("Pens down, show the answer", () => act("final_reveal"))] };
  }
  // One team at a time, lowest score first, like the show.
  const next = game.teams.filter((t) => !f.scored.includes(t.team)).sort((a, b) => a.score - b.score)[0];
  if (!next) return { cue: "One moment…" };
  const key = `final${game.id}-${next.team}`;
  if (entry.key !== key) entry = { key, team: next.team, amount: 0 };
  const score = (right) => act("final_score", { team: next.team, wager: entry.amount, right });
  if (next.max_wager === 0) {
    return { cue: `${next.name} had nothing to wager`, team: next.team, hold: LONG_HOLD_MS, body: [answer(card?.response ?? "", true)],
      actions: [button("Next", () => score(true))] };
  }
  return {
    cue: `${name(next.team)}: what did they wager?`,
    say: `${name(next.team)}, what did you write, and what did you bet?`,
    hold: LONG_HOLD_MS,   // the next team's buttons are right where this team's were
    team: next.team,
    body: [answer(card?.response ?? "", true),
      ...amount(entry, { min: 0, max: next.max_wager, step: WAGER_STEP,
      shortcuts: [["Nothing", 0], [`All in: ${money(next.max_wager)}`, next.max_wager]] })],
    actions: [button("✗ Wrong", () => score(false), "bad", `−${money(entry.amount)}`), button("✓ Right", () => score(true), "good", `+${money(entry.amount)}`)],
  };
}
