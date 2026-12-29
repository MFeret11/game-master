// The tablet by the TV, and any phone: everything there is to tap (SPEC §4).
//
// Three tabs: Now (what the night needs next), People and Games. Every device shows the
// same, so nobody needs one of their own. Each tap goes to the server with the step of
// the night it was made on; if the night has moved on, it doesn't count, which is also
// what keeps two people from skipping a step together.

import { Live, h } from "/static/live.js";
import { ask } from "/static/ask.js";
import { keepAwake } from "/static/awake.js";

const app = document.getElementById("app");
const toastBox = document.getElementById("toast");

const STEP_PAUSE_MS = 350;       // a double tap must not land on the next step's button
const BACK_TO_NOW_MS = 60000;    // left alone, the tablet is ready for the next person
const KINDS = ["1v1", "2v2", "3v3", "2v2v2", "free-for-all"];
const DRAWING = ["captains", "group", "games", "names", "awards", "finalists"];
const JUDGED = ["survey", "peril"];   // our games with a host's page (/judge)

/** @type {import("/static/types").Night} */
let night = null;
let tab = "now";
let voter = null;                // the judge who tapped their name: { match, player }
let missing = null;              // the match someone is missing from
let choosing = false;            // picking the group game by hand
let secret = { key: "", text: null };
let adding = { play: ["1v1"], judged: false, group: false };   // the new game's form
let busy = false;
let stepAt = 0;
let touched = Date.now();

async function act(action, extra = {}) {
  if (busy || performance.now() - stepAt < STEP_PAUSE_MS) return false;
  busy = true;
  try {
    const res = await fetch("/api/night", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, at: night?.at, ...extra }),
    });
    if (res.ok) return true;
    const { error, message } = await res.json().catch(() => ({}));
    if (error !== "moved_on") toast(message || "That didn't work. Try again.");
    return false;
  } catch {
    toast("Can't reach the TV. Is this on the same Wi-Fi?");
    return false;
  } finally {
    busy = false;
  }
}

let toastTimer = null;
function toast(text) {
  toastBox.textContent = text;
  toastBox.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toastBox.classList.remove("show"), 3500);
}

// Pieces -------------------------------------------------------------------------------

const name = (p) => night.players[p].name;
const names = (players) => players.map(name).join(" & ");
const against = (m) => m.sides.map(names).join(" vs ");
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.round(s) % 60).padStart(2, "0")}`;

const button = (text, onclick, props = {}) => h("button", { type: "button", onclick, ...props }, text);
const go = (text, onclick, extra = "") => button(text, onclick, { class: `rm-go ${extra}`, id: "go" });
const alt = (text, onclick) => button(text, onclick, { class: "rm-alt" });
const head = (title, words) => [h("h1", {}, title), words ? h("p", {}, words) : null];
const pick = (...buttons) => h("div", { class: "rm-pick" }, ...buttons);
const small = (...buttons) => h("div", { class: "rm-small" }, ...buttons);
const field = (id) => /** @type {HTMLInputElement} */ (document.getElementById(id));   // looked up each time: a redraw makes new ones
const steps = (words, ...buttons) => h("div", { class: "rm-steps" }, h("span", {}, words), ...buttons);
const rounds = () => steps(`${night.rounds} rounds tonight`,
  button("−", () => act("rounds", { count: night.rounds - 1 }), { "aria-label": "One round less" }),
  button("+", () => act("rounds", { count: night.rounds + 1 }), { "aria-label": "One round more" }));

// Who won: a tap on the winner, or on a judge's name to vote.
const result = (m, i) => (m.judges.length
  ? pick(...m.judges.map((p) => button(m.voted.includes(p) ? `${name(p)} voted` : name(p), () => { voter = { match: i, player: p }; draw(); }, { disabled: m.voted.includes(p) })))
  : pick(...m.sides.map((side, s) => button(names(side), () => act("won", { match: i, side: s })))));
const how = (m) => (m.judges.length ? "Judges, tap your name to vote" : m.game.judged ? "The room decides. Tap the winner" : "Tap the winner");

// The Now tab, by phase ------------------------------------------------------------------

const eyesOnTheTv = () => [...head("Eyes on the TV", "This waits while the TV draws."), alt("Skip to the result", () => act("drawn"))];

function whoIsMissing() {
  const m = night.matches[missing];
  return [...head("Who's missing?", `${m.game.name}. Tap them, and the TV draws a stand-in, who gets the point if they win.`),
    pick(...m.sides.flat().map((p) => button(name(p), () => { const match = missing; missing = null; act("stand_in", { match, player: p }); }))),
    alt("They're here, go back", () => { missing = null; draw(); })];
}

function vote() {
  const { match, player } = voter, m = night.matches[match];
  const cast = (side) => { voter = null; act("vote", { match, player, side }).then((ok) => { if (ok) toast("Voted. Pass it on!"); }); draw(); };
  return [...head(`${name(player)}, who won?`, `${m.game.name}. Nobody sees your vote, and the TV only says who won.`),
    pick(...m.sides.map((side, s) => button(names(side), () => cast(s)))),
    alt("Not me, go back", () => { voter = null; draw(); })];
}

function spotlight() {
  const { spot } = night, m = night.matches[spot.match];
  return [...head(m.game.name, against(m)),
    spot.has_secret ? h("div", { class: "rm-secret" }, "Only shown here", h("b", {}, secret.text ?? "…")) : null,
    spot.seconds ? go(spot.going ? "Stop the timer" : spot.left && spot.left < spot.seconds ? "Keep going" : `Start ${clock(spot.seconds)}`, () => act("timer")) : null,
    spot.can_change ? alt("Give us another one", () => act("another")) : null,
    h("p", { style: "margin-top:20px" }, how(m)), result(m, spot.match), alt("Back to the board", () => act("board"))];
}

// One of our games is on the TV.
function gameOn() {
  const { game, label, over, winners } = night.opened;
  if (game === "roulette") {
    return [...head(`${label} is on the TV`, "The controllers run it. It comes back here once a game has started."), alt("Back to the board", () => act("close_game"))];
  }
  const won = over && winners.length === 1;
  return [...head(over ? (won ? `${night.sides[winners[0]].name} won` : "It's a tie") : `${label} is on the TV`,
    over ? "Everyone on that side gets a point." : "Someone who isn't playing hosts it, on a phone or right here."),
    won ? go("Back to the night", () => act("side_won", { side: winners[0] })) : null,
    over && !won ? pick(...night.sides.map((s, i) => button(s.name, () => act("side_won", { side: i })))) : null,
    over ? null : h("a", { class: "rm-go", href: "/judge?night=1" }, "Host it here"),
    alt("Leave the game", async () => {
      if (await ask("Leave it without a winner?", [{ label: "Keep playing", value: false }, { label: "Leave", value: true, kind: "bad" }])) act("close_game");
    })];
}

const NOW = {
  lobby: () => {
    const { captains, teams, players } = night, ready = captains.length === teams.length;
    return [...head("Who's here?", "Type a name, or scan the code on the TV and do it on your phone."), addPerson(),
      steps(`${players.length} players, how many teams?`, ...[2, 3, 4].map((n) => button(String(n), () => act("count_teams", { count: n }), { "aria-pressed": String(teams.length === n) }))),
      go(ready ? "Start the draft" : captains.length ? "Draw the other captains" : "Draw captains", () => act("captains")),
      players.length ? h("p", { style: "margin-top:20px" }, "Or tap your captains:") : null,
      pick(...players.map((p, i) => button(p.name, () => act("captain", { player: i }), { class: captains.includes(i) ? "on" : "" })))];
  },
  draft: () => [...head(`${name(night.captains[night.picking])}, your pick`, "Call the name out, then tap it."),
    pick(...night.players.flatMap((p, i) => (p.team === null ? [button(p.name, () => act("draft", { player: i }))] : []))),
    alt("Deal the rest at random", () => act("draft_rest"))],
  teams: () => [...head("Name your teams", "Then make your flags. The night starts when you're ready."),
    ...night.teams.map((called, t) => h("label", { class: `rm-name t${t}` },
      h("input", { type: "text", id: `team${t}`, maxlength: 16, value: called, "aria-label": `Name for ${called}`, onchange: (e) => act("name_team", { team: t, name: e.target.value }) }))),
    rounds(), go("Start the night", () => act("start"))],
  call: () => (choosing && night.group_round
    ? [...head("Which one?", "It leaves the hat, as if it was drawn."),
      pick(...night.group_games.map((g) => button(g.used ? `${g.name} (played)` : g.name, () => { choosing = false; act("choose_group", { name: g.name }); }))),
      alt("Never mind, let's roll", () => { choosing = false; draw(); })]
    : [...head(name(night.roller), "You're up. Hit it."), go("Roll", () => act("roll"), "roll"),
      night.group_round ? alt("We know what we're playing", () => { choosing = true; draw(); }) : null]),
  group_play: () => [...head(night.pick.name, night.pick.rule),
    night.pick.opens ? go("Open it on the TV", () => act("open")) : null,
    h("p", { style: "margin-top:20px" }, night.pick.opens ? "Or play it your own way, and tap who won:" : "Who won?"),
    pick(...night.sides.map((s, i) => button(s.name, () => act("side_won", { side: i }), { class: s.team === null ? "" : `team t${s.team}` }))),
    alt("Nobody won, move on", () => act("no_winner"))],
  veto: () => [...head(night.vetoed ? "Veto used" : "Throw one out?", "One veto a wave, before anyone knows who's playing."),
    ...night.matches.map((m, i) => h("div", { class: "rm-match" }, h("strong", {}, m.game.name), h("small", {}, m.game.rule),
      night.vetoed ? null : small(button("Throw it out", () => act("veto", { match: i }))))),
    go("Bring out the names", () => act("names"))],
  ready: () => [...head("Everyone good?", "A re-roll needs everyone in the match to want it. Same players, new game."),
    ...night.matches.map((m, i) => h("div", { class: "rm-match" }, h("strong", {}, m.game.name), h("small", {}, against(m)),
      small(button(m.rerolled ? "Re-rolled" : "We all hate it", () => act("reroll", { match: i }), { disabled: m.rerolled }),
        button("Someone's missing", () => { missing = i; draw(); })))),
    go("Start the clock", () => act("clock"))],
  play: () => {
    if (night.spot) return spotlight();
    const left = night.matches.some((m) => m.winner === null);
    const end = night.wave === 0 && night.crews[1]?.length ? "On to the second wave" : "Take a break";
    return [...head(left ? "Who won?" : "That's everyone"),
      ...night.matches.map((m, i) => h("div", { class: "rm-match" }, h("strong", {}, m.game.name),
        h("small", {}, m.winner === null ? how(m) : `${names(m.sides[m.winner])} won`),
        m.winner === null ? result(m, i) : null,
        m.winner === null ? small(
          m.game.opens ? button("Open it on the TV", () => act("open", { match: i })) : button("Give it the TV", () => act("spotlight", { match: i })),
          button("Someone's missing", () => { missing = i; draw(); })) : null)),
      go(end, async () => {
        if (left && !await ask("Some matches have no winner yet. Move on anyway?", [{ label: "Wait", value: false }, { label: "Move on", value: true }])) return;
        act("next_wave");
      })];
  },
  rest: () => [...head("Break", "At zero the next round starts, whoever's in the room."),
    go("Call everyone back", () => act("call_back")), alt("5 more minutes", () => act("more_time")), rounds()],
  final_pick: () => [...head("Tap what the room picked", `Any game that suits ${night.finalists.length} players, played or not.`),
    alt("Draw for us", () => act("final_draw")), pick(...night.final_games.map((g) => button(g, () => act("final_game", { name: g }))))],
  final_play: () => [...head("Who's the Game Master?", "Winner takes all, whatever the scores say."),
    pick(...night.finalists.map((p) => button(name(p), () => act("crown", { player: p }), { class: `team t${night.players[p].team}` })))],
  end: () => [...head("That's the night", "Hand over the trophy."), go("New night", newNight)],
};

async function newNight() {
  if (await ask("Start a new night? This one's players and scores go away.", [{ label: "Keep this one", value: false }, { label: "New night", value: true, kind: "bad" }])) act("new");
}

function now() {
  const panel = DRAWING.includes(night.phase) ? eyesOnTheTv()
    : night.opened ? gameOn()
    : voter && night.matches[voter.match] ? vote()
    : missing !== null && night.matches[missing] ? whoIsMissing()
    : NOW[night.phase]();
  return [...panel, night.undo && !night.opened ? h("button", { type: "button", class: "rm-alt rm-undo", onclick: () => act("undo", { at: null }) }, `Undo ${night.undo}`) : null];
}

// People ------------------------------------------------------------------------------------

function addPerson() {
  const add = async (e) => {
    e.preventDefault();
    // Empty at once, for the next name; back in the box if this one was refused.
    const typed = field("newname").value;
    field("newname").value = "";
    field("newname").focus();
    if (!await act("add_player", { name: typed, at: null }) && !field("newname")?.value) field("newname").value = typed;
  };
  return h("form", { class: "rm-form", onsubmit: add }, h("div", { class: "line" },
    h("input", { type: "text", id: "newname", maxlength: 14, placeholder: "Name", "aria-label": "Name", autocomplete: "off" }), h("button", { type: "submit" }, "Add")));
}

async function changePerson(p) {
  const them = night.players[p], teams = night.teams.map((called, t) => ({ called, t })).filter(({ t }) => them.team !== null && t !== them.team);
  const what = await ask(them.name, [{ label: "Never mind", value: null }, { label: "Change the name", value: "name" },
    ...teams.map(({ called, t }) => ({ label: `Move to ${called}`, value: t })),
    ...(night.phase === "lobby" ? [{ label: "Remove", value: "remove", kind: "bad" }] : [])]);
  if (what === "name") {
    const to = prompt("Name", them.name);
    if (to && to.trim() !== them.name) act("rename_player", { player: p, name: to, at: null });
  } else if (what === "remove") act("remove_player", { player: p });
  else if (what !== null) act("move_player", { player: p, team: what, at: null });
}

const people = () => [...head(`${night.players.length} people`, "Skip a round, no questions asked: they're back in the next one. Going home keeps their points."), addPerson(),
  h("div", { class: "rm-list" }, ...night.players.map((p, i) => h("div", {},
    button(p.name, () => changePerson(i), { class: `who ${p.team === null ? "" : `t${p.team}`} ${p.home ? "off" : ""}` }),
    p.home ? null : button(p.skip ? "Skipping next" : "Skip a round", () => act("skip_round", { player: i, at: null }), { class: "act", "aria-pressed": String(p.skip) }),
    button(p.home ? "Went home" : "Going home", () => act("go_home", { player: i, at: null }), { class: "act", "aria-pressed": String(p.home) }))))];

// Games -----------------------------------------------------------------------------------------

function games() {
  const left = night.challenges.filter((g) => !g.used).length;
  const add = async (e) => {
    e.preventDefault();
    if (await act("add_game", { name: field("newgame").value, rule: field("newrule").value, ...adding, at: null })) {
      field("newgame").value = field("newrule").value = "";
      toast("It's in the hat.");
    }
  };
  const chip = (text, on, flip) => button(text, () => { flip(); draw(); }, { "aria-pressed": String(on) });
  const row = (g, words) => h("div", { class: g.used ? "off" : "" }, h("span", { style: "flex:1;font-weight:700" }, g.name), h("small", {}, g.used ? "played" : words));
  return [...head(`${left} challenges left`, "A game leaves the hat once it's played. Add your own:"),
    h("form", { class: "rm-form", onsubmit: add },
      h("input", { type: "text", id: "newgame", maxlength: 28, placeholder: "What's it called?", "aria-label": "Game's name", autocomplete: "off" }),
      h("input", { type: "text", id: "newrule", maxlength: 60, placeholder: "One sentence: how do you win?", "aria-label": "Rule", autocomplete: "off" }),
      h("div", { class: "rm-chips" }, chip("Whole room", adding.group, () => { adding.group = !adding.group; }),
        ...(adding.group ? [] : [...KINDS.map((k) => chip(k, adding.play.includes(k), () => { adding.play = adding.play.includes(k) ? adding.play.filter((x) => x !== k) : [...adding.play, k]; })),
          chip("Judged", adding.judged, () => { adding.judged = !adding.judged; })])),
      h("div", { class: "line" }, h("button", { type: "submit", style: "flex:1" }, "Put it in the hat"))),
    h("div", { class: "rm-list" }, ...night.challenges.map((g) => row(g, g.play.join(", "))), ...night.group_games.map((g) => row(g, "whole room"))),
    alt("Start a new night", newNight)];
}

// Drawing ------------------------------------------------------------------------------------------

const TABS = { now: ["Now", now], people: ["People", people], games: ["Games", games] };

function draw() {
  if (!night) return app.replaceChildren(...head("Game Master", "Open the night on the TV, and this fills in by itself."));
  // What's being typed stays, wherever the cursor is.
  const inputs = () => /** @type {NodeListOf<HTMLInputElement>} */ (app.querySelectorAll("input[id]"));
  const typed = new Map([...inputs()].map((el) => [el.id, el.value]));
  const focused = /** @type {HTMLInputElement} */ (document.activeElement);
  const typing = focused?.id, at = focused?.selectionStart;
  app.replaceChildren(
    h("nav", { class: "rm-tabs" }, ...Object.entries(TABS).map(([key, [label]]) =>
      button(label, () => { tab = key; draw(); scrollTo(0, 0); }, { "aria-pressed": String(tab === key) }))),
    ...TABS[tab][1]().filter(Boolean));
  for (const el of inputs()) {
    if (!typed.has(el.id) || (el.id.startsWith("team") && el.id !== typing)) continue;
    el.value = typed.get(el.id);
    if (el.id === typing) { el.focus(); try { el.setSelectionRange(at, at); } catch { /* not a text field */ } }
  }
}

async function loadSecret() {
  const { spot } = night, key = spot?.has_secret ? `${night.at}:${spot.match}:${spot.n}` : "";
  if (key === secret.key) return;
  secret = { key, text: null };
  if (!key) return;
  try {
    const body = await (await fetch("/api/night/secret", { cache: "no-store" })).json();
    if (secret.key === key) { secret.text = body.secret; draw(); }
  } catch { secret.key = ""; }                  // the next update asks again
}

addEventListener("pointerdown", () => { touched = Date.now(); });
setInterval(() => {
  if (Date.now() - touched < BACK_TO_NOW_MS || (tab === "now" && !voter && missing === null && !choosing)) return;
  tab = "now";
  voter = missing = null;
  choosing = false;
  draw();
}, 5000);

const live = new Live({
  onMessage: (msg) => {
    if (msg.type !== "state") return;
    const before = night;
    night = msg.state.night;
    if (before && night && (before.at !== night.at || before.id !== night.id)) {
      stepAt = performance.now();
      voter = missing = null;
      choosing = false;
      if (tab === "now") scrollTo(0, 0);
    }
    if (night) loadSecret();
    draw();
  },
  onStatus: (status) => document.getElementById("banner").classList.toggle("show", status === "offline"),
});
live.start();
keepAwake();
draw();
