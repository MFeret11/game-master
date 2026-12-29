// The night on the TV: display only (SPEC §4). The tablet and the phones do the tapping
// (remote.js), the server decides (night.py), and this page puts on the show.
//
// Most screens just draw the state. In five phases (DRAWS) the server has already drawn
// something and the TV reveals it bit by bit; when it's done it says so ("drawn"), and the
// night moves on. If someone taps Skip, or the page is reloaded, nothing is lost: the
// result was decided before the show began.

import { Live, h } from "/static/live.js";
import { sounds, jingle } from "/static/sounds.js";
import { MUSIC, setMusic, musicAgain } from "/static/playlist.js";

const root = document.getElementById("tv");
const flash = document.getElementById("flash");
const FINALISTS_MS = 12000;      // how long bringing up the finalists may take, however many
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

/** @type {import("/static/types").Night} */
let night = null;
let run = 0;            // bumped to stop whatever is being revealed
/** @type {{ up?: any, landed?: number[], filled?: number[], now?: string, award?: number }} */
let show = null;        // while revealing: how far it has got, { landed, filled, up }
let respin = null;      // one card being drawn again: { match, player }
let just = "";          // what landed a moment ago, so only that bumps
let deadlines = {};     // when each countdown ends, by this TV's clock: { night, spot }
let songOn = false;
let ownSong = null;     // the group's own song, an <audio>
let info = {};
let rung = {};          // countdowns that have run out, so each rings once

fetch("/api/info", { cache: "no-store" }).then((r) => r.json()).then((i) => { info = i; draw(); }).catch(() => {});

const act = (action, extra = {}) => fetch("/api/night", {
  method: "POST", headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ action, at: night.at, ...extra }),
}).catch(() => {});   // no server: the next state sorts it out

// Words ---------------------------------------------------------------------------------

const name = (p) => night.players[p].name;
const team = (p) => night.players[p].team;
const list = (players) => players.map(name).join(", ").replace(/, ([^,]*)$/, " and $1");
const clock = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
const secondsTo = (which) => Math.max(0, Math.ceil((deadlines[which] - Date.now()) / 1000));
const inSong = () => night.phase === "rest" && secondsTo("night") <= night.song;
const waveName = () => (night.crews[1]?.length ? (night.wave ? "Second wave" : "First wave") : "Everybody at once");

// Pieces ----------------------------------------------------------------------------------

const top = (what, right = null) => h("header", { class: "nt-top" },
  h("span", { class: "nt-mark" }, "GAMEMASTER"),
  night.round ? h("span", { class: "nt-round" }, `Round ${night.round} of ${night.rounds}`) : null,
  h("span", { class: "nt-what" }, what), right);
const foot = (...words) => h("footer", { class: "nt-foot" }, ...words);
const big = (...children) => h("section", { class: "nt-big" }, ...children);
const title = (text, extra = "") => h("h1", { class: `${text.length > 9 ? "long" : ""} ${extra}` }, text);
const bump = (key) => (just === key ? "landed" : "");
const plate = (text, t = null, extra = "") => h("span", { class: `nt-plate ${t === null ? "" : `team t${t}`} ${extra}` }, text);
const versus = (plates, word = "vs") => h("div", { class: `nt-vs ${plates.length > 3 ? "many" : ""}` },
  ...plates.flatMap((p, i) => (i && word ? [word, p] : [p])));
const joinCard = (small = false) => h("aside", { class: `nt-join ${small ? "small" : ""}` },
  h("img", { src: "/qr.svg", alt: "QR code for this party's page" }),
  small ? "Just got here?" : "Scan to join",
  small ? null : h("small", {}, (info.join_url || "").replace(/^https?:\/\/|\/$/g, "")));

function scores() {
  if (night.scores_hidden) return h("aside", { class: "nt-scores" }, h("h3", {}, "Scores"), h("p", {}, "Hidden until the final."));
  const order = night.players.map((p, i) => ({ ...p, i })).sort((a, b) => b.points - a.points || a.i - b.i);
  return h("aside", { class: "nt-scores", style: `--n:${Math.max(18, order.length)}` }, h("h3", {}, "Scores"),
    ...order.map((p) => h("p", { class: `t${p.team} ${p.out || p.home ? "off" : ""}` }, h("span", {}, p.name), String(p.points))));
}

const withScores = (main) => h("section", { class: "nt-body-grid" }, main, scores());

function teams(picking = null) {
  const members = (t) => night.players.map((_, p) => p).filter((p) => team(p) === t && p !== night.captains[t]);
  return h("section", { class: "nt-teams", style: `--teams:${night.teams.length};--cols:${night.teams.length > 2 ? 1 : 2}` },
    ...night.teams.map((called, t) => {
      const people = [night.captains[t], ...members(t)].filter((p) => p !== undefined && !night.players[p].home);
      return h("div", { class: `nt-team t${t} ${picking === t ? "on" : ""} ${people.length > (night.teams.length > 2 ? 7 : 14) ? "many" : ""}` },
        h("h2", {}, called),
        h("div", {}, ...people.map((p) => h("span", { class: bump(`p${p}`) }, name(p), p === night.captains[t] ? h("small", {}, " captain") : null))));
    }));
}

// The order the places on a card fill in: one from each side, then their partners.
const places = (m) => m.sides[0].flatMap((_, k) => m.sides.map((_, s) => [s, k]));

// How big a card's names can be. Partners are stacked, so the height depends on the biggest
// side; the width on how many sides there are and the longest name.
const NAMES_VW = 45, VS_VW = 4, GAP_VW = .8, LETTER = .47;    // a wide capital, as a share of its size
function nameSize(m) {
  const count = m.sides.length, tall = [.5, .35, .22][m.sides[0].length - 1];
  const longest = Math.max(...m.sides.flat().map((p) => name(p).length), 4);
  const each = (NAMES_VW - (count - 1) * (m.kind === "free-for-all" ? GAP_VW : VS_VW)) / count;
  return `--sh:calc(var(--h)*${tall});--s:min(calc(var(--h)*${tall * .74}),8vh,${(each / (longest * LETTER)).toFixed(2)}vw)`;
}

function row(m, i) {
  // What's up so far: during a reveal, only what has landed; from then on, all of it.
  const landed = show?.landed ? show.landed[i] : 2;          // 0 no card yet, 1 its game is spinning, 2 it's up
  const filled = show?.filled ? show.filled[i] : ["games", "veto"].includes(night.phase) ? 0 : Infinity;
  if (!landed) return h("div", { class: "nt-row empty" });
  const spinning = respin?.match === i && respin.player === null;
  const game = landed === 1 || spinning
    ? h("div", { class: "nt-game blank" }, h("b", { "data-tumble": true }, "?"))
    : h("div", { class: `nt-game ${m.game.name.length > 16 ? "long-name" : ""} ${m.game.rule.length > 40 ? "long-rule" : ""} ${bump(`g${i}`)}` }, h("b", {}, m.game.name), h("span", {}, m.game.rule),
      m.game.bag || m.game.place ? h("i", {}, [m.game.bag && `Bag ${m.game.bag}`, m.game.place].filter(Boolean).join(" · ")) : null);
  const order = places(m);
  const sides = m.sides.map((side, s) => h("div", { class: `nt-side ${m.winner === null ? "" : m.winner === s ? "won" : "lost"}` },
    ...side.map((p, k) => {
      const at = order.findIndex(([a, b]) => a === s && b === k);
      const tumbling = (respin?.match === i && respin.player === p) || (show?.now === `${i}-${at}`);
      if (tumbling || at >= filled) return h("div", { class: "nt-slot", "data-tumble": tumbling }, "");
      return h("div", { class: `nt-slot in ${bump(`${i}-${at}`)}` }, name(p));
    })));
  const judging = ["ready", "play"].includes(night.phase) && m.judges.length
    ? h("div", { class: "nt-judges" }, m.winner === null ? ["Judges: ", h("b", {}, list(m.judges))] : "The judges have voted") : null;
  return h("div", { class: "nt-row" }, game,
    h("div", { class: "nt-who", style: nameSize(m) },
      h("div", { class: "nt-sides" }, ...(m.kind === "free-for-all" ? sides : sides.flatMap((s, k) => (k ? [h("em", {}, "vs"), s] : [s])))),
      judging));
}

const rowHeight = (count) => `--h:${Math.min(24, (76 - 1.5 * (count - 1)) / count)}vh`;

// Screens -----------------------------------------------------------------------------------

function wave() {
  const done = night.matches.filter((m) => m.winner !== null).length, late = night.phase === "play";
  const what = { games: "What are we playing?", veto: "Anything we hate?", names: "Who's got what?", ready: "Find your people",
    play: `${done} of ${night.matches.length} done` }[night.phase];
  const next = night.wave === 0 && night.crews[1]?.length
    ? ["Up next: ", h("b", {}, night.crews[1].map(name).join(", "))] : ["Last matches, then a break."];
  const words = night.phase === "veto" ? (night.vetoed ? ["Veto used. These are the games."] : ["The room can throw out ", h("b", {}, "one"), " game before the names go up."])
    : night.phase === "ready" ? ["Everyone in a match hates it? You can re-roll it ", h("b", {}, "once"), "."] : next;
  return [top(`${waveName()} · ${what}`, late ? h("span", { class: "nt-clock", "data-clock": "night" }, clockText("night")) : null),
    withScores(h("div", { class: "nt-rows", style: rowHeight(night.matches.length) }, ...night.matches.map(row))), foot(...words)];
}

function spotlight() {
  const { spot } = night, m = night.matches[spot.match], words = spot.show || m.game.rule;
  const plates = m.sides.map((side) => plate(side.map(name).join(" & ")));
  return [top(m.game.name),
    big(title(words, words.length > 14 ? "long" : ""), versus(plates, m.kind === "free-for-all" ? "" : "vs"),
      spot.seconds ? h("div", { class: "nt-timer", "data-clock": "spot" }, clockText("spot")) : null),
    foot(...(m.judges.length ? ["Judges: ", h("b", {}, list(m.judges))] : spot.show ? [m.game.rule] : []))];
}

const SCREENS = {
  lobby: () => [top("Who's here"),
    h("section", { class: "nt-lobby" },
      night.players.length
        ? h("div", { class: `nt-names ${night.players.length > 24 ? "many" : ""}` }, ...night.players.map((p, i) => h("span", { class: `${night.captains.includes(i) ? "captain" : ""} ${bump(`p${i}`)}` }, p.name)))
        : big(h("p", {}, "Nobody yet. Be the first!")),
      joinCard()),
    foot(`${night.players.length} here, ${night.teams.length} teams. Add your name on the tablet, or scan the code.`)],
  captains: () => [top("The captains"),
    big(h("p", {}, "Leading the teams tonight"),
      versus(night.captains.map((p, t) => (t < show.up ? plate(name(p), t, bump(`c${t}`)) : blank(t === show.up))), "")), foot()],
  draft: () => [top(`The draft · ${name(night.captains[night.picking])}'s pick`), teams(night.picking),
    h("div", { class: "nt-names nt-pool" }, ...night.players.flatMap((p) => (p.team === null ? [h("span", {}, p.name)] : [])))],
  teams: () => [top("Teams are set"), teams(), foot(`${night.rounds} rounds. Late to the party? Add your name on the tablet.`)],
  call: () => [top(night.group_round ? "Group game" : `Challenges · ${waveName()}`),
    big(h("p", {}, night.group_round ? "Everybody plays this one" : "Everybody gets one"), title(`${name(night.roller)}, come roll`)), foot()],
  group: () => [top("Group game"), big(h("h1", { class: "long", "data-tumble": true }, "?"), h("p", {}, " ")), foot()],
  group_play: () => {
    const split = night.sides.length < night.teams.length;
    const sides = split && night.teams.length === 3
      ? h("div", { class: "nt-halves" }, ...night.sides.map((s) => h("div", {}, h("b", {}, s.name), s.players.map(name).join(", "))))
      : versus(night.sides.map((s) => plate(s.name, s.team)));
    return [top("Group game"), withScores(big(title(night.pick.name, "landed"), h("p", {}, night.pick.rule), sides)),
      foot(split ? "This one needs two sides, so the teams mix. " : "", "Everyone on the winning side gets a point.")];
  },
  games: wave, veto: wave, names: wave, ready: wave,
  play: () => (night.spot ? spotlight() : wave()),
  rest: () => (inSong()
    ? [top(""), big(title("Come sit down"), h("div", { class: "nt-count", "data-clock": "night" }, clockText("night")),
      h("p", {}, `${list(night.captains)}, round up your teams`)), foot()]
    : [top("Break"),
      withScores(big(h("p", {}, "Back in"), h("div", { class: "nt-count", "data-clock": "night" }, clockText("night")),
        h("p", {}, `Next: ${night.last_round ? "awards, and the final" : night.next_is_group ? "a group game" : "challenges"}`))),
      foot("When the song plays, come back. Just got here? Add your name on the tablet.")]),
  awards: () => {
    const award = night.awards[show.award], won = award.team === null
      ? award.players.map((p) => plate(name(p), team(p), "landed")) : [plate(night.teams[award.team], award.team, "landed")];
    return [top("Awards"), big(h("p", {}, "The award for"), title(award.name, "long"),
      versus(show.up ? won : [blank(true)], ""), h("p", {}, show.up ? award.why : "\u00a0")), foot()];
  },
  finalists: () => [top("The final"),
    big(h("p", {}, "The best of each team"),
      versus(night.finalists.map((p, i) => (i < show.up ? plate(name(p), team(p), bump(`f${i}`)) : blank(i === show.up))), "")), foot()],
  final_pick: () => [top("The final"),
    big(versus(night.finalists.map((p) => plate(name(p), team(p))), ""), title("What are they playing?"), h("p", {}, "The room decides. Shout it out.")), foot()],
  final_play: () => [top("The final"),
    big(title(night.pick.name, "landed"), h("p", {}, night.pick.rule), versus(night.finalists.map((p) => plate(name(p), team(p))))), foot("Winner takes the trophy.")],
  end: () => [top(""),
    withScores(big(h("img", { class: "nt-trophy", src: "/static/trophy.png", alt: "" }), h("p", {}, "Game Master"), title(name(night.champion)))), foot()],
};
const blank = (tumbling) => h("span", { class: "nt-plate blank", "data-tumble": tumbling }, "?");

function draw() {
  if (!night || (DRAWS[night.phase] && !show)) return;   // a reveal draws itself once it starts
  root.replaceChildren(...SCREENS[night.phase]());
  just = "";
}

// Countdowns ----------------------------------------------------------------------------------

function clockText(which) {
  const left = which === "spot" && !night.spot.going ? night.spot.left : secondsTo(which);
  if (night.phase === "rest") return inSong() ? String(left) : clock(left);
  return left ? clock(left) : "Time!";
}

setInterval(() => {
  if (!night) return;
  for (const el of /** @type {NodeListOf<HTMLElement>} */ (root.querySelectorAll("[data-clock]"))) el.textContent = clockText(el.dataset.clock);
  if (night.phase === "rest") {
    if (inSong() && !songOn) startSong();
    if (!inSong() && songOn) stopSong();        // someone added five minutes
    if (!secondsTo("night")) ringOnce(`rest${night.at}`, () => act("rest_over"));
  }
  if (night.phase === "play" && !night.spot && !secondsTo("night")) ringOnce(`play${night.at}`, sounds.timeUp);
  if (night.spot?.going && !secondsTo("spot")) ringOnce(`spot${deadlines.spot}`, sounds.timeUp);
}, 250);

function ringOnce(key, ring) {
  if (rung[key]) return;
  rung[key] = true;
  ring();
  if (key.startsWith("rest")) setTimeout(() => { delete rung[key]; }, 3000);   // it didn't get through: ask again
}

// "Come sit down": always the same song, so people learn what it means.
function startSong() {
  songOn = true;
  setMusic(live, MUSIC.under);
  if (night.own_song) {
    ownSong = new Audio("/api/night/song");
    ownSong.play().catch(() => sounds.champion());   // the browser wants a click first: the jingle needs none
  } else {
    sounds.champion();
    for (let at = 3.2; at < night.song - 1; at += 3.2) setTimeout(() => { if (songOn) jingle("start"); }, at * 1000);
  }
  draw();
}

function stopSong() {
  songOn = false;
  ownSong?.pause();
  ownSong = null;
  draw();
}

// The show --------------------------------------------------------------------------------------

const wait = (ms) => new Promise((done) => setTimeout(done, calm ? Math.min(ms, 150) : ms));
const any = (words) => words[Math.floor(Math.random() * words.length)];

// Words tumble through the marked place, slower and slower. False if something else took over.
async function tumble(words, ms, mine) {
  const from = performance.now(), length = calm ? 100 : ms;
  let last = null;
  while (performance.now() - from < length) {
    if (mine !== run) return false;
    const el = root.querySelector("[data-tumble]");
    if (el) {
      const choices = words.length > 1 ? words.filter((w) => w !== last) : words;
      last = any(choices);
      el.textContent = last;
      el.classList.add("tumbling");
      sounds.clack();
    }
    const done = (performance.now() - from) / length;
    await wait(55 + 260 * done * done);
  }
  return mine === run;
}

// Sounds are for the big moments: a landing is a low clunk, and only the last of a draw gets the ding.
function land(key, last) {
  just = key;
  sounds.reelStop();
  if (last) sounds.chosen(.05);
  draw();
}

const DRAWS = {
  async captains(mine) {
    show = { up: night.shown };
    draw();
    await wait(400);
    while (show.up < night.captains.length) {
      if (!await tumble(night.players.map((p) => p.name), 2000, mine)) return;
      show.up++;
      land(`c${show.up - 1}`, show.up === night.captains.length);
      await wait(800);
      if (mine !== run) return;
    }
    await wait(600);
  },
  async group(mine) {
    show = {};
    draw();
    sounds.rumble();
    if (await tumble(night.group_games.map((g) => g.name), 3800, mine)) jingle("start");
  },
  async games(mine) {
    show = { landed: night.matches.map(() => 0), filled: night.matches.map(() => 0) };
    draw();
    for (const i of night.matches.keys()) {
      show.landed[i] = 1;
      draw();
      const last = i === night.matches.length - 1;
      if (!await tumble(night.challenges.map((g) => g.name), last ? 2600 : 1500, mine)) return;
      show.landed[i] = 2;
      land(`g${i}`, last);
      await wait(650);
      if (mine !== run) return;
    }
  },
  // The first name lands on every card, then the opponents come round: for a while, everyone has half a match.
  async names(mine) {
    show = { filled: night.matches.map(() => 0) };
    draw();
    sounds.rumble();
    await wait(700);
    const turns = [];
    for (let k = 0; k < 6; k++) night.matches.forEach((m, i) => { if (k < places(m).length) turns.push([i, k]); });
    const left = new Set(night.matches.flatMap((m) => m.sides.flat()));
    for (const [turn, [i, k]] of turns.entries()) {
      if (mine !== run) return;
      const toGo = turns.length - turn;
      if (toGo <= 3) sounds.heartbeat();
      show.now = `${i}-${k}`;
      draw();
      if (!await tumble([...left].map(name), toGo === 1 ? 700 : k ? 1500 : 950, mine)) return;
      const [s, n] = places(night.matches[i])[k];
      left.delete(night.matches[i].sides[s][n]);
      show.filled[i] = k + 1;
      show.now = null;
      land(`${i}-${k}`, toGo === 1);
      await wait(k ? 450 : 250);
    }
    await wait(500);
  },
  async awards(mine) {
    for (const [i, award] of night.awards.entries()) {
      show = { award: i, up: false };
      draw();
      await wait(1200);                      // long enough to read what it's for
      const words = award.team === null ? night.players.map((p) => p.name) : night.teams;
      if (mine !== run || !await tumble(words, 1700, mine)) return;
      show.up = true;
      land("", true);
      await wait(3000);
      if (mine !== run) return;
    }
  },
  async finalists(mine) {
    show = { up: 0 };
    draw();
    await wait(900);
    const each = Math.min(2400, FINALISTS_MS / night.finalists.length);   // a crowd of tied players goes quicker
    while (show.up < night.finalists.length) {
      if (!await tumble(night.players.map((p) => p.name), each, mine)) return;
      show.up++;
      land(`f${show.up - 1}`, show.up === night.finalists.length);
      await wait(each / 3);
      if (mine !== run) return;
    }
  },
};

async function reveal() {
  const mine = ++run;
  respin = null;
  await DRAWS[night.phase](mine);
  if (mine === run) act("drawn");
}

// A veto, a re-roll or a stand-in: one place on one card is drawn again.
async function spinAgain() {
  const mine = ++run, { match, player } = night.spin;
  respin = { match, player };
  draw();
  if (player === null) sounds.lever();
  const words = player === null ? night.challenges.map((g) => g.name) : night.players.map((p) => p.name);
  const finished = await tumble(words, player === null ? 2200 : 1800, mine);
  if (!finished) return;
  respin = null;
  const m = night.matches[match];
  land(player === null ? `g${match}` : `${match}-${places(m).findIndex(([s, k]) => m.sides[s][k] === player)}`, true);
}

function announce(text) {
  flash.textContent = text;
  flash.classList.remove("show");
  void flash.offsetWidth;          // so the same animation can start over
  flash.classList.add("show");
}

// Live updates ---------------------------------------------------------------------------------------

const waveDone = (n) => n?.phase === "play" && n.matches.every((m) => m.winner !== null);

function update(now) {
  const before = night;
  night = now;
  deadlines = { night: Date.now() + (now.left ?? 0) * 1000, spot: Date.now() + (now.spot?.left ?? 0) * 1000 };
  if (now.opened) return location.replace(`/${now.opened.game}?night=1`);    // one of our games: its own page takes over
  const moved = !before || before.id !== now.id || before.at !== now.at;
  if (moved) {
    run++;
    show = respin = null;
    if (songOn) stopSong();
  }
  if (before && before.phase === "lobby" && now.players.length > before.players.length) just = `p${now.players.length - 1}`;
  if (before?.phase === "draft") {
    const picked = now.players.findIndex((p, i) => p.team !== null && before.players[i]?.team === null);
    if (picked >= 0) { just = `p${picked}`; sounds.reelStop(); }
  }
  if (before && now.said && now.said.n !== before.said?.n) {
    announce(now.said.text);
    if (now.phase === "rest") sounds.rightAnswer(true);        // a group game: the whole room was in it
  }
  if (before && waveDone(now) && !waveDone(before)) sounds.right();
  if (moved && before && now.phase === "play") sounds.gameStart();
  if (moved && before && now.phase === "final_play") sounds.gameStart();
  if (moved && before && now.phase === "end") sounds.champion();
  setMusic(live, DRAWS[now.phase] || songOn ? MUSIC.low : MUSIC.full);
  if (moved && DRAWS[now.phase]) return reveal();
  if (before && !moved && now.spin && now.spin.n !== before.spin?.n) return spinAgain();
  draw();
}

const live = new Live({
  onMessage: (msg) => { if (msg.type === "state" && msg.state.night) update(msg.state.night); },
  onStatus: (status) => {
    document.getElementById("banner").classList.toggle("show", status === "offline");
    if (status === "online") musicAgain(live);
  },
});
live.start();
