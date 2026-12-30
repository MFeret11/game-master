// A guest's own phone (/me): type your name once, and it shows your team, what you play, what
// you judge and when you're up. It can't run the night: that's the tablet (remote.js).
//
// The phone remembers who it is by the player's id, which stays the same when someone is
// renamed, or when others are taken off the list.

import { Live, h } from "/static/shared/live.js";
import { ask } from "/static/shared/ask.js";
import { post } from "/static/shared/post.js";
import { toast } from "/static/shared/toast.js";
import { MY_ID, alt, button, clock, field, go, head, line, list, names, tablet, teamClass } from "/static/night/tablet.js";

const AT_HOME = location.protocol !== "https:";   // not over the internet, where only the guests' pages open (front_door.py)
const TICK_MS = 250;
const BEFORE_THE_TEAMS = ["lobby", "plan", "captains", "dealing", "draft"];

const app = document.getElementById("app");
let runsOut = 0;                 // when the break or the half ends, by this phone's clock

const myId = () => localStorage.getItem(MY_ID) ?? "";
const me = () => tablet.night.players.findIndex((p) => p.id === myId());

function draw() {
  const { night } = tablet;
  const typed = field("myname")?.value, typing = document.activeElement?.id === "myname";
  if (!night) return app.replaceChildren(...head("Game Master", "The night hasn't started yet. This fills in by itself."));
  app.replaceChildren(...(me() < 0 ? whoAreYou() : myPage()).filter(Boolean));
  const box = field("myname");
  if (box && typed) box.value = typed;
  if (box && typing) box.focus();
}

// Every tap ---------------------------------------------------------------------------------

/** Something about me, for the server. Gives its answer, or null if it was refused. */
async function tell(action, more = {}) {
  try {
    const answer = await post("/api/night/me", { action, id: myId(), ...more });
    const said = await answer.json().catch(() => ({}));
    if (answer.ok) return said;
    toast(said.message || "That didn't work. Try again.");
  } catch {
    toast(AT_HOME ? "Can't reach the TV. Is this phone on the same Wi-Fi?" : "Can't reach the TV. Scan its code again.");
  }
  return null;
}

function iAm(id) {
  localStorage.setItem(MY_ID, id);
  draw();
  scrollTo(0, 0);
}

// Who's this? --------------------------------------------------------------------------------

function whoAreYou() {
  const { players, phase } = tablet.night;
  if (phase === "end") return head("That's the night", "Thanks for playing.");
  const join = async (e) => {
    e.preventDefault();
    const joined = await tell("join", { name: field("myname").value });
    if (joined) iAm(joined.id);
  };
  return [
    ...head("Who are you?", "This phone will show your team, what you play and what you judge."),
    h("form", { class: "rm-form", onsubmit: join }, h("div", { class: "line" },
      h("input", { type: "text", id: "myname", maxlength: 14, placeholder: "Your name", "aria-label": "Your name", autocomplete: "off" }),
      h("button", { type: "submit" }, "Join"))),
    players.length ? line("Already on the list? Tap your name.") : null,
    h("div", { class: "rm-pick" }, ...players.map((p) => button(p.name, () => iAm(p.id), { class: teamClass(p.team) }))),
    AT_HOME ? button("Run the night from here", runTheNight, { class: "rm-alt rm-undo" }) : null,
  ];
}

async function runTheNight() {
  if (await ask("This opens the tablet's page, which can change anything about the night. One is enough.", [
    { label: "Stay here", value: false }, { label: "Open it", value: true }])) location.href = "/";
}

// My page -------------------------------------------------------------------------------------

function myPage() {
  const { night } = tablet, my = night.players[me()];
  return [badge(my), ...(my.home ? wentHome() : now(my)), my.home || night.phase === "end" ? null : button("More", () => more(my), { class: "rm-alt rm-undo" })];
}

function badge(my) {
  const { teams, captains } = tablet.night;
  const team = my.team === null ? "No team yet" : `${teams[my.team]}${captains[my.team] === me() ? ", captain" : ""}`;
  return h("div", { class: `me-badge ${teamClass(my.team)}` },
    h("div", {}, h("b", {}, my.name), h("span", {}, team)),
    my.team === null || my.points === null ? null : h("div", { class: "points" }, h("b", {}, my.points), h("span", {}, my.points === 1 ? "point" : "points")));
}

const wentHome = () => [
  ...head("Good night!", "Your points stay on the board."),
  go("I'm back", () => tell("home", { on: false })),
];

// Behind one button, so that nobody goes home by accident.
async function more(my) {
  const teamsAreSet = !BEFORE_THE_TEAMS.includes(tablet.night.phase);
  const what = await ask(my.name, [
    { label: "Never mind", value: null },
    ...(teamsAreSet ? [{ label: my.skip ? "Play the next round after all" : "Skip the next round", value: "skip" }, { label: "I'm going home", value: "home" }] : []),
    { label: "Change my name", value: "rename" },
    { label: `I'm not ${my.name}`, value: "forget" },
    ...(AT_HOME ? [{ label: "Run the night from here", value: "run" }] : []),
  ]);
  if (what === "skip") tell("skip", { on: !my.skip });
  if (what === "home") tell("home", { on: true });
  if (what === "forget") iAm("");
  if (what === "run") runTheNight();
  if (what !== "rename") return;
  const to = prompt("Your name", my.name);
  if (to && to.trim() !== my.name) tell("rename", { name: to });
}

// What's going on, for me. While the TV draws, the phone has the result already, and mustn't give it away.
function now(my) {
  const { night } = tablet;
  if (night.drawing) return head("Eyes on the TV", "It's drawing.");
  if (night.opened) return head(night.opened.label, "It's on the TV.");
  return [...PANELS[night.phase](my), my.skip ? line("You're skipping the next round.") : null];
}

const waiting = () => head("You're in", "Teams come next. Watch the TV.");
const PANELS = { lobby: waiting, plan: waiting, draft, teams, call, group_play: groupGame, veto, ready: challenges, play: challenges,
  rest, final_pick: final, final_play: final, end };

function draft(my) {
  const { captains, picking, teams: called } = tablet.night;
  if (captains[picking] === me()) return head("Your pick!", "Say who you want, out loud.");
  return my.team === null ? head("The draft", `${called[picking]} is picking.`) : head(`You're on ${called[my.team]}`);
}

function teams(my) {
  const { players, teams: called } = tablet.night;
  const others = players.map((_, i) => i).filter((i) => i !== me() && players[i].team === my.team);
  return head(`You're on ${called[my.team]}`, others.length ? `With ${list(others)}.` : "");
}

const sittingOut = () => head("You're sitting this one out", "You're back in the next round.");

function call(my) {
  const { roller, players, group_round } = tablet.night;
  if (roller === me()) return [h("div", { class: "me-up" }, h("b", {}, "You're up!"), h("span", {}, "Go to the tablet and roll."))];
  if (my.out) return sittingOut();
  return head(group_round ? "Next: a group game" : "Next: challenges", roller === null ? "" : `${players[roller].name} is rolling.`);
}

function groupGame() {
  const { pick, sides } = tablet.night, mine = sides.find((s) => s.players.includes(me()));
  if (!mine) return sittingOut();
  const others = mine.players.filter((p) => p !== me());
  return [card("play", "You play", pick, [`On ${mine.name}`, others.length ? `with ${list(others)}` : ""].filter(Boolean).join(", "))];
}

function veto() {
  return [
    ...head("Anything you hate?", "The room can throw out one of these. The names come next."),
    h("ul", { class: "me-games" }, ...tablet.night.matches.map((m) => h("li", {}, m.game.name))),
  ];
}

function challenges() {
  const { matches, wave, phase } = tablet.night;
  const mine = matches.filter((m) => m.judges.includes(me()) || m.sides.some((s) => s.includes(me()))).sort((a, b) => a.wave - b.wave);
  if (!mine.length) return sittingOut();
  return [
    phase === "play" ? h("p", { class: "me-clock", "data-left": "Time!" }, timeLeft("Time!")) : null,
    ...mine.map((m) => matchCard(m, matches.indexOf(m), m.wave < wave || m.winner !== null ? "" : m.wave === wave ? "Now" : "Next")),   // "": it's over
  ];
}

function matchCard(m, match, when) {
  const mySide = m.sides.findIndex((s) => s.includes(me())), result = m.winner !== null ? `${names(m.sides[m.winner])} won.` : when ? "" : "Nobody won.";
  if (mySide < 0) {
    const voting = m.panel && tablet.night.phase === "play" && when === "Now" && !m.voted.includes(me());
    const words = !m.panel ? "Keep an eye on it, and say who won." : m.voted.includes(me()) ? votesIn(m) : "You vote here when it's over.";
    return card("judge", "You judge", m.game, m.sides.map(names).join(" vs "), when, result || (voting ? "" : words), voting ? ballot(m, match) : null);
  }
  const others = m.sides[mySide].filter((p) => p !== me());
  const facing = m.sides.filter((_, side) => side !== mySide).map(names).join(" and ");
  const who = `${others.length ? `With ${list(others)}, against` : "Against"} ${facing}`;
  return card("play", "You play", m.game, who, when, m.winner === mySide ? "You won!" : result);
}

const votesIn = (m) => (m.voted.length === m.judges.length ? "All votes are in. Watch the TV!" : `You voted. ${m.voted.length} of ${m.judges.length} votes are in.`);

// A vote can't be changed, so it asks first.
function ballot(m, match) {
  const { at } = tablet.night;
  const vote = async (side) => {
    if (await ask(`Your vote: ${names(m.sides[side])}?`, [{ label: "Go back", value: false }, { label: "Vote", value: true }])) tell("vote", { at, match, side });
  };
  return h("div", { class: "me-vote" }, h("p", { class: "more" }, "Who won? The TV won't say how you voted."),
    h("div", { class: "rm-pick" }, ...m.sides.map((players, side) => button(names(players), () => vote(side)))));
}

/** One game of mine: when it is, what it is, and who with. */
function card(kind, label, game, who, when = "", more = "", votes = null) {
  const where = [game.bag && `Bag ${game.bag}`, game.place].filter(Boolean).join(", ");
  return h("section", { class: `me-card ${kind} ${more && !when ? "done" : ""}` },
    h("header", {}, h("b", {}, label), when ? h("span", {}, when) : null),
    h("h2", {}, game.name), h("p", {}, game.rule), h("p", { class: "who" }, who),
    where ? h("p", {}, where) : null, more ? h("p", { class: "more" }, more) : null, votes);
}

function rest() {
  const { last_round, next_is_group } = tablet.night;
  return [
    ...head("Break", last_round ? "The awards and the final are next." : next_is_group ? "A group game is next." : "Challenges are next."),
    h("p", { class: "me-clock", "data-left": "Come sit down!" }, timeLeft("Come sit down!")),
  ];
}

function final() {
  const { finalists, pick, phase } = tablet.night, inIt = finalists.includes(me());
  if (phase === "final_play" && inIt) return [card("play", "The final", pick, `Against ${list(finalists.filter((p) => p !== me()))}`)];
  return head(inIt ? "You're in the final!" : "The final",
    phase === "final_play" ? `${list(finalists)} play ${pick.name}.` : "The room picks the game. Shout it out.");
}

function end() {
  const { champion } = tablet.night;
  return champion === me() ? head("You won the night!", "The trophy is yours.") : head("That's the night", `${names([champion])} won the trophy.`);
}

// The clock, and the connection -----------------------------------------------------------------

function timeLeft(whenOver) {
  const left = Math.max(0, Math.ceil((runsOut - Date.now()) / 1000));
  return left ? clock(left) : whenOver;
}

setInterval(() => {
  for (const el of /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll("[data-left]"))) el.textContent = timeLeft(el.dataset.left);
}, TICK_MS);

const live = new Live({
  onMessage: (msg) => {
    if (msg.type !== "state") return;
    tablet.night = msg.state.night;
    runsOut = Date.now() + (tablet.night?.left ?? 0) * 1000;
    draw();
  },
  onStatus: (status) => document.getElementById("banner").classList.toggle("show", status === "offline"),
});
live.start();
draw();
