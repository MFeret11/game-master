// The tablet by the TV: it runs the evening (the TV has the same buttons, for a controller).
//
// Three tabs: Play (the draw, and the box that's open), People (names, rivals, teams) and Games
// (the list; host_games.js). Everything is on the server, so any number of them can be open.

import { ask } from "/static/shared/ask.js";
import { keepAwake } from "/static/shared/awake.js";
import { Live, h } from "/static/shared/live.js";
import { SIZE_WORDS, minutes } from "/static/shelf/boxes.js";
import { hasNames, people as playing } from "/static/shelf/matches.js";
import { games } from "/static/shelf/host_games.js";
import { btn, onRedraw, redraw, seconds, send, tablet } from "/static/shelf/host_state.js";
import { IN_SHORT, keepingPoints, playoffs, standings } from "/static/shelf/points.js";

const TEAM = { red: "Red", blue: "Blue" };
const PER_SIDE_MAX = 20, PER_SIDE_GUESS = 4;       // with no teams to count
const app = document.getElementById("app");

/** @type {{ tab: "play" | "people" | "games", perSide: number | null, judges: boolean, name: string, picked: string | null }} */
const ui = { tab: "play", perSide: null, judges: true, name: "", picked: null };

// Play -----------------------------------------------------------------------------------------------

function play() {
  const { shelf } = tablet, { draw } = shelf;
  if (draw && seconds() < draw.start + draw.seconds) return [h("h2", {}, "Drawing…"), h("p", { class: "quiet" }, "Look at the TV."), btn("Skip the show", () => send("skip_show"))];
  if (!draw) return drawing();
  const several = draw.kind === "split" || draw.kind === "finale";
  const title = { room: "The whole room plays", one: "Off the shelf", split: `Split round: ${draw.games.length} ${draw.games.length > 1 ? "games" : "game"}`, finale: "Playoffs: pick one" }[draw.kind];
  return [h("h2", {}, title),
    draw.kind === "split" && !hasNames(draw) && h("p", { class: "quiet" }, "The teams decide who plays what."),
    ...draw.games.map((g) => out(g)),
    draw.kind !== "finale" && shelf.players.some((p) => p.team) && h("div", { class: "line" }, ...["red", "blue"].map((color) =>
      btn(`${TEAM[color]} won the round`, () => send("played", { won: color }), `grow big ${color}`))),
    draw.kind !== "finale" && btn(draw.kind === "split" ? "We played them all" : "We played it", () => send("played"), "big main"),
    draw.kind === "finale" && shelf.held && btn(`We played ${shelf.held}`, () => send("played"), "big main"),
    btn(several ? "Put them all back" : "Put it back", async () => {
      if (several && shelf.held) await send("put_back");       // the box in front first
      send("put_back");
    })];
}

function drawing() {
  const { left, players, scene } = tablet.shelf;
  const count = (color) => players.filter((p) => p.team === color).length;
  const teams = Math.max(count("red"), count("blue")), perSide = ui.perSide ?? (teams || PER_SIDE_GUESS);
  const step = (by) => () => { ui.perSide = Math.min(PER_SIDE_MAX, Math.max(1, perSide + by)); redraw(); };
  const { season_won: champs } = tablet.shelf;
  const playoffGames = h("div", { class: "card" }, btn("Playoffs: three games to pick from", () => send("draw_finale"), "big main"),
    h("p", { class: "quiet" }, keepingPoints(tablet.shelf) ? playoffs(tablet.shelf) : IN_SHORT));
  return [
    champs && h("h2", {}, `${TEAM[champs]} won the season. Time for the playoffs.`),
    champs && playoffGames,
    scene !== "shelf" && btn("Show the shelf on the TV", () => send("show", { scene: "shelf" })),
    h("div", { class: "card" }, btn("Whole-room game", () => send("draw_room"), "big main"), h("p", { class: "quiet" }, `${left.room} left`)),
    h("div", { class: "card" }, btn("Split round", () => send("draw_split", { per_side: teams ? undefined : perSide, judges: ui.judges }), "big main"),
      teams ? h("p", { class: "quiet" }, "Everyone plays, against someone new each time.")
        : h("div", { class: "line stepper" }, h("span", { class: "grow" }, "People on a side"), btn("−", step(-1), "", { "aria-label": "Fewer" }), h("b", {}, perSide), btn("+", step(1), "", { "aria-label": "More" })),
      h("div", { class: "line" }, btn("With judges", () => { ui.judges = true; redraw(); }, "grow", { "aria-pressed": String(ui.judges) }),
        btn("Everyone plays at once", () => { ui.judges = false; redraw(); }, "grow", { "aria-pressed": String(!ui.judges) })),
      h("p", { class: "quiet" }, `${left["1v1"]} left for 1v1, ${left["2v2"]} for 2v2, ${left["3v3"]} for 3v3`)),
    !champs && playoffGames,
    btn("Show the supplies on the TV", () => send("show", { scene: "supplies" })),
  ];
}

/** A game that's out, with everything its box can do if it's the one in front. */
function out(match) {
  const { shelf } = tablet, { name, size } = match, game = shelf.games.find((g) => g.name === name), front = shelf.held === name;
  return h("div", { class: `card ${front ? "held" : ""}` },
    h("h3", {}, shelf.draw.kind === "split" ? `${SIZE_WORDS[size]}: ${name}` : name),
    // Tap the side that won, if you like. Nothing waits for it.
    hasNames(shelf.draw) && h("div", { class: "line" }, ...["red", "blue"].map((color) =>
      btn(`${match.won === color ? "🏆 " : ""}${playing(shelf, match[color])}`, () => send("match_won", { game: name, team: color }), `grow side ${color}`, { "aria-pressed": String(match.won === color) }))),
    game.rule && h("p", {}, game.rule),
    game.needs?.length ? h("ul", { class: "needs" }, ...game.needs.map((line) => h("li", {}, line))) : h("p", { class: "quiet" }, game.needs ? "Needs nothing but people" : "Supplies not filled in yet"),
    h("div", { class: "line" },
      !front && btn("Show it on the TV", () => send("pick_up", { game: name })),
      front && btn(shelf.lid ? "Close the box" : "Open the box", () => send("turn_lid", { on: !shelf.lid })),
      front && game.seconds && (shelf.clock ? btn("Stop the timer", () => send("stop_clock")) : btn(`Start ${minutes(game.seconds)}`, () => send("start_clock"))),
      front && game.opens && btn(shelf.playing ? "Back from the game" : "Play it on the TV", () => send(shelf.playing ? "stop_playing" : "play")),
      front && shelf.draw.kind !== "room" && shelf.draw.kind !== "one" && btn("Back to all of them", () => send("put_back")),
      shelf.draw.kind !== "one" && btn("Swap it", () => send("swap", { game: name }))));
}

// People -----------------------------------------------------------------------------------------------

function people() {
  const { shelf } = tablet, { players, reveal, scene } = shelf;
  if (reveal && seconds() < reveal.start + reveal.order.length * shelf.pair_seconds) return [h("h2", {}, "Red or Blue?"), h("p", { class: "quiet" }, "Look at the TV."), btn("Skip the show", () => send("skip_show"))];
  const byId = Object.fromEntries(players.map((p) => [p.id, p])), split = players.some((p) => p.team);
  if (!byId[ui.picked]) ui.picked = null;
  const picked = byId[ui.picked];
  const add = async (e) => {
    e.preventDefault();
    if (ui.name.trim() && await send("add_player", { name: ui.name })) { ui.name = ""; redraw(); document.getElementById("name")?.focus(); }
  };
  const counting = keepingPoints(shelf);
  const person = (p) => btn(counting ? `${p.name} · ${shelf.points[p.id]}` : p.name, () => tap(p), p.team || "", { "aria-pressed": String(ui.picked === p.id) });
  const tap = async (p) => {
    const before = ui.picked;
    ui.picked = !before ? p.id : null;
    redraw();
    if (before && before !== p.id) await send("rivals", { player: before, other: p.id });
  };
  const pairs = players.filter((p) => p.rival && p.id < p.rival), alone = players.filter((p) => !p.rival);
  return [
    h("form", { class: "line", onsubmit: add },
      h("div", { class: "grow" }, h("input", { id: "name", placeholder: "Add a name", autocomplete: "off", maxlength: 14, value: ui.name, oninput: (e) => { ui.name = e.target.value; } })),
      h("button", { class: "btn main" }, "Add")),
    h("p", { class: "quiet" }, picked ? `Now tap ${picked.name}'s rival.` : players.length ? `${players.length} here. Tap two names to make them rivals: about as good as each other, so they go on opposite teams.` : "Nobody yet."),
    picked && h("div", { class: "line" },
      picked.rival && btn("Not rivals", () => { ui.picked = null; send("not_rivals", { player: picked.id }); }),
      picked.team && btn(`Move to ${picked.team === "red" ? "Blue" : "Red"}`, () => { ui.picked = null; send("switch_team", { player: picked.id }); }),
      btn("Remove", () => { ui.picked = null; send("remove_player", { player: picked.id }); })),
    ...(split ? [h("div", { class: "sides" }, ...["red", "blue"].map((color) => {
      const team = standings(shelf, players.filter((p) => p.team === color));
      return h("div", { class: "card" }, h("h3", {}, `${color === "red" ? "Red" : "Blue"}: ${team.length}`), h("div", { class: "people" }, ...team.map(person)));
    }))] : [
      h("div", { class: "people" }, ...pairs.map((p) => h("div", { class: "pair" }, person(p), "vs.", person(byId[p.rival])))),
      h("div", { class: "people" }, ...alone.map(person)),
    ]),
    split && h("div", { class: "card" }, h("h3", {}, "Rounds won"), h("p", { class: "quiet" }, "First to four takes the season. Everyone gets a point for each round their team wins, and for each match of their own. Only if you want to keep score here."),
      ...["red", "blue"].map((color) => h("div", { class: "line stepper" }, h("span", { class: "grow" }, TEAM[color]),
        ...[-1, 1].map((by) => btn(by < 0 ? "−" : "+", () => send("set_score", { ...shelf.score, [color]: shelf.score[color] + by }), "", { "aria-label": `${TEAM[color]}, one ${by < 0 ? "less" : "more"}` })).flatMap((b, i) => (i ? [h("b", {}, shelf.score[color]), b] : [b]))))),
    players.length > 1 && btn(split ? "Split them again" : "Split into Red and Blue", async () => {
      if (split && !await ask("Split everyone again? The teams will change.", [{ label: "Keep these teams", value: false }, { label: "Split again", value: true, kind: "bad" }])) return;
      send("split_teams");
    }, split ? "" : "big main"),
    scene === "teams" ? btn("Show the shelf on the TV", () => send("show", { scene: "shelf" })) : btn(split ? "Show the teams on the TV" : "Show the names on the TV", () => send("show", { scene: "teams" })),
    (players.length > 0 || shelf.played.length > 0) && btn("New evening", async () => {
      if (await ask("Start a new evening? Everyone's name goes, and every played game is back on the shelf.", [
        { label: "Keep this one", value: false }, { label: "New evening", value: true, kind: "bad" }])) send("new_evening");
    }),
  ];
}

// The page -----------------------------------------------------------------------------------------------

/** @type {Record<string, [string, () => any[]]>} */
const TABS = { play: ["Play", play], people: ["People", people], games: ["Games", games] };

function draw() {
  const { shelf } = tablet;
  if (!shelf) return;
  const typing = /** @type {HTMLInputElement} */ (document.activeElement), { id, selectionStart: at } = typing || {};
  app.replaceChildren(...[
    h("nav", { class: "tabs" }, ...Object.entries(TABS).map(([key, [words]]) =>
      btn(words, () => { ui.tab = /** @type {any} */ (key); ui.picked = null; redraw(); scrollTo(0, 0); }, "", { "aria-pressed": String(ui.tab === key) }))),
    shelf.problem && h("p", { class: "card" }, `There's a mistake in the games file, so the last good list is in use. ${shelf.problem}`),
    ...TABS[ui.tab][1](),
    ui.tab !== "games" && shelf.undo && btn(`Undo ${shelf.undo}`, () => send("undo"), "ghost"),
  ].filter(Boolean));
  // Drawing makes new text boxes: the cursor goes back to where it was.
  const same = /** @type {HTMLInputElement} */ (id && document.getElementById(id));
  if (same && same !== document.activeElement && "value" in same) {
    same.focus({ preventScroll: true });
    try { same.setSelectionRange(at, at); } catch { /* not a text field */ }
  }
}

/** The TV is putting on a show: draw again once it's over. */
let curtain = 0;
function whenTheShowEnds({ draw: out, reveal, pair_seconds }) {
  clearTimeout(curtain);
  const ends = Math.max(out ? out.start + out.seconds : 0, reveal ? reveal.start + reveal.order.length * pair_seconds : 0);
  if (ends > seconds()) curtain = setTimeout(redraw, (ends - seconds()) * 1000 + 50);
}

onRedraw(draw);
new Live({
  onMessage: (msg) => {
    if (msg.type !== "state") return;
    const before = tablet.shelf?.draw?.start;
    tablet.shelf = msg.state.shelf;
    tablet.ahead = msg.state.shelf.now - Date.now() / 1000;
    if (before !== msg.state.shelf.draw?.start && ui.tab === "play") scrollTo(0, 0);
    whenTheShowEnds(msg.state.shelf);
    redraw();
  },
  onStatus: (status) => document.getElementById("banner").classList.toggle("show", status === "offline"),
}).start();
keepAwake();
