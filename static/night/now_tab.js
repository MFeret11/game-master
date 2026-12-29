// The Now tab: what the night needs next, one panel per phase (gamemaster/night has the phases).

import { h } from "/static/shared/live.js";
import { ask } from "/static/shared/ask.js";
import { nameForm } from "/static/night/people_tab.js";
import { act, against, alt, button, clock, go, head, line, matchBox, name, names, open, pick, small, stepper, tablet,
  teamClass } from "/static/night/tablet.js";
import { toast } from "/static/shared/toast.js";

export function nowTab() {
  const { night } = tablet;
  const undo = night.undo && !night.opened
    ? button(`Undo ${night.undo}`, () => act("undo", { at: null }), { class: "rm-alt rm-undo" }) : null;
  return [...panel(), undo];
}

function panel() {
  const { night, voter, missing } = tablet;
  if (night.drawing) return eyesOnTheTv();
  if (night.opened) return gameOn();
  if (voter && night.matches[voter.match]) return vote();
  if (missing !== null && night.matches[missing]) return whoIsMissing();
  return PANELS[night.phase]();
}

const eyesOnTheTv = () => [
  ...head("Eyes on the TV", "This waits while the TV draws."),
  alt("Skip to the result", () => act("drawn")),
];

const PANELS = { lobby, draft, teams, call, group_play: groupGame, veto, ready, play, rest, final_pick: pickFinal, final_play: final, end };

// Before the first round ------------------------------------------------------------------

function lobby() {
  const { captains, teams, players } = tablet.night;
  const start = captains.length === teams.length ? "Start the draft" : captains.length ? "Draw the other captains" : "Draw captains";
  return [
    ...head("Who's here?", "Type a name, or scan the code on the TV and do it on your phone."),
    nameForm(),
    stepper(`${players.length} players, how many teams?`, ...[2, 3, 4].map((count) =>
      button(String(count), () => act("count_teams", { count }), { "aria-pressed": String(teams.length === count) }))),
    go(start, () => act("captains")),
    players.length ? line("Or tap your captains:") : null,
    pick(...players.map((p, player) =>
      button(p.name, () => act("captain", { player }), { class: captains.includes(player) ? "on" : "" }))),
  ];
}

function draft() {
  const { captains, picking, players } = tablet.night;
  const left = players.map((_, player) => player).filter((player) => players[player].team === null);
  return [
    ...head(`${name(captains[picking])}, your pick`, "Call the name out, then tap it."),
    pick(...left.map((player) => button(name(player), () => act("draft", { player })))),
    alt("Deal the rest at random", () => act("draft_rest")),
  ];
}

function teams() {
  return [
    ...head("Name your teams", "Then make your flags. The night starts when you're ready."),
    ...tablet.night.teams.map((called, team) => h("label", { class: `rm-name t${team}` },
      h("input", {
        type: "text", id: `team${team}`, maxlength: 64, value: called, "aria-label": `Name for ${called}`,
        onchange: (e) => act("name_team", { team, name: e.target.value }),
      }))),
    howManyRounds(),
    go("Start the night", () => act("start")),
  ];
}

function howManyRounds() {
  const { rounds } = tablet.night;
  return stepper(`${rounds} rounds tonight`,
    button("−", () => act("rounds", { count: rounds - 1 }), { "aria-label": "One round less" }),
    button("+", () => act("rounds", { count: rounds + 1 }), { "aria-label": "One round more" }));
}

// A round ---------------------------------------------------------------------------------

function call() {
  const { roller, group_round, group_games } = tablet.night;
  if (tablet.choosing && group_round) {
    return [
      ...head("Which one?", "It leaves the hat, as if it was drawn."),
      pick(...group_games.map((g) => button(g.used ? `${g.name} (played)` : g.name, () => {
        tablet.choosing = false;
        act("choose_group", { name: g.name });
      }))),
      alt("Never mind, let's roll", () => open(() => { tablet.choosing = false; })),
    ];
  }
  return [
    ...head(name(roller), "You're up. Hit it."),
    go("Roll", () => act("roll"), "roll"),
    group_round ? alt("We know what we're playing", () => open(() => { tablet.choosing = true; })) : null,
  ];
}

function groupGame() {
  const { pick: game, sides } = tablet.night;
  return [
    ...head(game.name, game.rule),
    game.opens ? go("Open it on the TV", () => act("open")) : null,
    line(game.opens ? "Or play it your own way, and tap who won:" : "Who won?"),
    pick(...sides.map((s, side) => button(s.name, () => act("side_won", { side }), { class: teamClass(s.team) }))),
    alt("Nobody won, move on", () => act("no_winner")),
  ];
}

function rest() {
  return [
    ...head("Break", "At zero the next round starts, whoever's in the room."),
    go("Call everyone back", () => act("call_back")),
    alt("5 more minutes", () => act("more_time")),
    howManyRounds(),
  ];
}

// One of our own games is on the TV (Household Quarrel, Peril, the Cabinet).
function gameOn() {
  const { opened: { game, label, over, winners }, sides } = tablet.night;
  if (game === "roulette") {
    return [
      ...head(`${label} is on the TV`, "The controllers run it. It comes back here once a game has started."),
      alt("Back to the board", () => act("close_game")),
    ];
  }
  const leave = alt("Leave the game", async () => {
    const sure = await ask("Leave it without a winner?", [
      { label: "Keep playing", value: false }, { label: "Leave", value: true, kind: "bad" }]);
    if (sure) act("close_game");
  });
  if (!over) {
    return [
      ...head(`${label} is on the TV`, "Someone who isn't playing hosts it, on a phone or right here."),
      h("a", { class: "rm-go", href: "/judge?night=1" }, "Host it here"),
      leave,
    ];
  }
  const everyone = "Everyone on that side gets a point.";
  if (winners.length === 1) {
    return [...head(`${sides[winners[0]].name} won`, everyone), go("Back to the night", () => act("side_won", { side: winners[0] })), leave];
  }
  return [...head("It's a tie", everyone), pick(...sides.map((s, side) => button(s.name, () => act("side_won", { side })))), leave];
}

// A wave of challenges ---------------------------------------------------------------------

function veto() {
  const { matches, vetoed } = tablet.night;
  return [
    ...head(vetoed ? "Veto used" : "Throw one out?", "One veto a wave, before anyone knows who's playing."),
    ...matches.map((m, match) => matchBox(m, m.game.rule,
      vetoed ? null : small(button("Throw it out", () => act("veto", { match }))))),
    go("Bring out the names", () => act("names")),
  ];
}

function ready() {
  return [
    ...head("Everyone good?", "A re-roll needs everyone in the match to want it. Same players, new game."),
    ...tablet.night.matches.map((m, match) => matchBox(m, against(m), small(
      button(m.rerolled ? "Re-rolled" : "We all hate it", () => act("reroll", { match }), { disabled: m.rerolled }),
      someoneMissing(match)))),
    go("Start the clock", () => act("clock")),
  ];
}

function play() {
  const { matches, spot, wave, crews } = tablet.night;
  if (spot) return spotlight();
  const unfinished = matches.some((m) => m.winner === null);
  const moveOn = async () => {
    if (unfinished && !await ask("Some matches have no winner yet. Move on anyway?", [
      { label: "Wait", value: false }, { label: "Move on", value: true }])) return;
    act("next_wave");
  };
  return [
    ...head(unfinished ? "Who won?" : "That's everyone"),
    ...matches.map((m, match) => (m.winner !== null
      ? matchBox(m, `${names(m.sides[m.winner])} won`)
      : matchBox(m, howToDecide(m), decide(m, match), small(
        m.game.opens ? button("Open it on the TV", () => act("open", { match })) : button("Give it the TV", () => act("spotlight", { match })),
        someoneMissing(match))))),
    go(wave === 0 && crews[1]?.length ? "On to the second wave" : "Take a break", moveOn),
  ];
}

// One match has the whole TV.
function spotlight() {
  const { spot, matches } = tablet.night, m = matches[spot.match];
  const timer = spot.going ? "Stop the timer" : spot.left && spot.left < spot.seconds ? "Keep going" : `Start ${clock(spot.seconds)}`;
  return [
    ...head(m.game.name, against(m)),
    spot.has_secret ? h("div", { class: "rm-secret" }, "Only shown here", h("b", {}, tablet.secret ?? "…")) : null,
    spot.seconds ? go(timer, () => act("timer")) : null,
    spot.can_change ? alt("Give us another one", () => act("another")) : null,
    line(howToDecide(m)),
    decide(m, spot.match),
    alt("Back to the board", () => act("board")),
  ];
}

// Who won: a tap on the winner, or on a judge's name to vote.
const howToDecide = (m) => (m.judges.length ? "Judges, tap your name to vote"
  : m.game.judged ? "The room decides. Tap the winner" : "Tap the winner");

function decide(m, match) {
  if (!m.judges.length) return pick(...m.sides.map((players, side) => button(names(players), () => act("won", { match, side }))));
  return pick(...m.judges.map((player) => {
    const voted = m.voted.includes(player);
    return button(voted ? `${name(player)} voted` : name(player), () => open(() => { tablet.voter = { match, player }; }), { disabled: voted });
  }));
}

function vote() {
  const { match, player } = tablet.voter, m = tablet.night.matches[match];
  const cast = async (side) => {
    open(() => { tablet.voter = null; });
    if (await act("vote", { match, player, side })) toast("Voted. Pass it on!");
  };
  return [
    ...head(`${name(player)}, who won?`, `${m.game.name}. Nobody sees your vote, and the TV only says who won.`),
    pick(...m.sides.map((players, side) => button(names(players), () => cast(side)))),
    alt("Not me, go back", () => open(() => { tablet.voter = null; })),
  ];
}

const someoneMissing = (match) => button("Someone's missing", () => open(() => { tablet.missing = match; }));

function whoIsMissing() {
  const match = tablet.missing, m = tablet.night.matches[match];
  const standIn = (player) => {
    tablet.missing = null;
    act("stand_in", { match, player });
  };
  return [
    ...head("Who's missing?", `${m.game.name}. Tap them, and the TV draws a stand-in, who gets the point if they win.`),
    pick(...m.sides.flat().map((player) => button(name(player), () => standIn(player)))),
    alt("They're here, go back", () => open(() => { tablet.missing = null; })),
  ];
}

// The end -----------------------------------------------------------------------------------

function pickFinal() {
  const { finalists, final_games } = tablet.night;
  return [
    ...head("Tap what the room picked", `Any game that suits ${finalists.length} players, played or not.`),
    alt("Draw for us", () => act("final_draw")),
    pick(...final_games.map((game) => button(game, () => act("final_game", { name: game })))),
  ];
}

function final() {
  const { finalists, players } = tablet.night;
  return [
    ...head("Who's the Game Master?", "Winner takes all, whatever the scores say."),
    pick(...finalists.map((player) => button(name(player), () => act("crown", { player }), { class: teamClass(players[player].team) }))),
  ];
}

function end() {
  return [...head("That's the night", "Hand over the trophy."), go("New night", newNight)];
}

export async function newNight() {
  const sure = await ask("Start a new night? This one's players and scores go away.", [
    { label: "Keep this one", value: false }, { label: "New night", value: true, kind: "bad" }]);
  if (sure) act("new");
}
