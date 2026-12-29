// A game on the TV: what Peril and Household Quarrel do the same way. The connection, the title
// screen, a first game so people can join, the controllers, a line over the page, quitting.
//
// Each page (peril.js, survey.js) says what is its own and calls putOn(show):
//   name          "peril" or "survey", as in its address
//   title         its title screen (title.js, TITLES)
//   playing(game) -> true from the start of the game to its final scores
//   update(before, game)   a new state: play its sounds, draw it
//   buzz(team)    a team's controller, or its number key, was pressed
//   newGame(game) -> what a new game keeps from this one (optional)
//   picked(teams) the controllers have picked these teams (optional)
//   teamSlots     how many teams a controller can pick (optional)

import { Live } from "/static/shared/live.js";
import { dialogOpen } from "/static/shared/ask.js";
import { setServerPads } from "/static/shared/controllers.js";
import { backToNight, followNight, fromNight, NIGHT_TITLE_MS } from "/static/shared/from_night.js";
import { setupGamepads, closeLobby, gameStarts, pickTeams, refreshPicker, rememberTeams } from "/static/gameshow/gamepad.js";
import { judgeCard, judgeOn, phonesChanged, playersCard } from "/static/gameshow/phones.js";
import { dismissTitle, showTitle } from "/static/gameshow/title.js";

let show = null;        // what the page passed to putOn
let game = null;        // the latest state of its game
let live = null;
let canQuit = false;    // the console's launcher is running this screen
let settingUp = false;

const started = () => Boolean(game) && game.status !== "setup";
const playing = () => Boolean(game) && show.playing(game);

/** The TV only sends what the controllers do; the rest is the judge's. Says whether it worked. */
export async function act(action, args = {}) {
  try {
    const answer = await fetch(`/api/${show.name}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, ...args }),
    });
    return answer.ok;
  } catch {
    toast("Can't reach the server.");
    return false;
  }
}

let toastTimer = null;
export function toast(words, ms = 3500) {
  const box = document.getElementById("toast");
  box.textContent = words;
  box.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.classList.remove("show"), ms);
}

export function putOn(what) {
  show = what;
  live = new Live({
    onMessage: (msg) => {
      if (msg.type === "pads") setServerPads(msg.pads);
      if (msg.type === "phones") phones(msg);
      if (msg.type === "state") {
        followNight(msg.state, show.name, live);
        newState(msg.state[show.name]);
      }
    },
    onStatus: (status) => document.getElementById("banner").classList.toggle("show", status === "offline"),
  });
  live.start();
  showTitle(show.title);
  if (fromNight) setTimeout(dismissTitle, NIGHT_TITLE_MS);
  fetch("/api/info", { cache: "no-store" }).then((r) => r.json()).then((info) => { canQuit = info.can_quit; }).catch(() => {});
  setupGamepads(controllers());
  document.addEventListener("keydown", (e) => {    // also how USB arcade buttons that type a key work
    if (e.metaKey || e.ctrlKey || e.altKey || dialogOpen()) return;
    if (/^[1-9]$/.test(e.key)) show.buzz(Number(e.key));
  });
}

function newState(now) {
  const before = game;
  game = now;
  if (!game) setUpFirstGame();
  // The judge moved on: the title screen and the team picker step aside.
  if (before && game?.status !== before.status) {
    dismissTitle();
    if (before.status === "setup" && playing()) gameStarts();
    else if (started() || !game) closeLobby();
  }
  show.update(before, game);
  if (before && game?.status === "setup" && before.id !== game.id) {
    if (before.status === "done") showTitle(show.title);
    pickTeams();
  }
  refreshPicker();
  if (playing()) rememberTeams();
}

// No game yet: set one up with the usual settings, so the teams can join (phones or
// controllers) before the judge does. The judge can still change everything, and starts it.
async function setUpFirstGame() {
  if (settingUp) return;
  settingUp = true;
  await act("new");
  settingUp = false;
}

// Someone picked a team on their phone buzzer: say so while setting up.
function phones(msg) {
  const joined = phonesChanged(msg, show.name);
  if (game?.status !== "setup") return;
  for (const team of joined) toast(`A phone joined ${game.teams.find((t) => t.team === team)?.name}`);
}

// What gamepad.js needs to know about this page.
const controllers = () => ({
  game: show.name,
  teams: () => game?.teams || [],
  teamSlots: show.teamSlots,
  playing,
  started,
  onBuzz: show.buzz,
  onTeams: show.picked || (() => {}),
  joinCodes: () => [playersCard(), judgeCard()],
  onNewGame: async () => {
    if (!await act("new", show.newGame?.(game))) toast("No new game yet. Try again.");
  },
  judgeOn,
  onChangeJudge: () => live.send({ type: "change_judge" }),
  canQuit: () => canQuit || fromNight,
  onQuit: async () => {
    if (fromNight) return backToNight();
    toast("Closing Game Master…", 10000);
    await fetch("/api/quit", { method: "POST" }).catch(() => {});
  },
});
