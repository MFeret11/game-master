// The TV's screens, one per phase of the night. They only draw what tv_state.js holds.

import { codeFor } from "/static/shared/addresses.js";
import { h, nameSize } from "/static/shared/live.js";
import { clockText, inSong } from "/static/night/tv_clock.js";
import { big, blank, bump, fit, foot, panels, sign, strip, title, top, withScores } from "/static/night/tv_pieces.js";
import { list, name, team, tv } from "/static/night/tv_state.js";
import { spotlight, wave } from "/static/night/tv_wave.js";

const NOTHING = "\u00a0";        // a line that keeps its height
const WITH_SCORES = 72;          // vw: what's left beside the scores

export const SCREENS = {
  lobby, plan, captains, draft, dealing: teams, teams, call, group: groupDraw, group_play: groupGame,
  games: wave, veto: wave, names: wave, ready: wave, play: () => (tv.night.spot ? spotlight() : wave()),
  rest, awards, finalists, final_pick: pickFinal, final_play: final, end,
};

// Before the first round ------------------------------------------------------------------

function lobby() {
  const { players } = tv.night;
  const size = fit(players.map((p) => p.name), 64, 68, { most: 13, gap: 3, line: 1.75 });
  const names = h("div", { class: "nt-names", style: `font-size:${size.toFixed(2)}vh` }, ...players.map((p, i) => h("span", { class: bump(`p${i}`) }, p.name)));
  return [
    top("Who's here"),
    h("section", { class: "nt-lobby" }, players.length ? names : big(title("Nobody yet", "long"), h("p", {}, "Be the first!")),
      h("aside", { class: "nt-join" }, h("b", {}, "Scan to join"), h("img", { src: codeFor("me", tv.info), alt: "QR code for this party's page" }),
        tv.info?.internet ? h("small", {}, "Cell data or any Wi-Fi") : null,
        h("small", {}, (tv.info?.internet ? "At home: " : "") + (tv.info?.join_url ?? "").replace(/^https?:\/\/|\/$/g, "")))),
    foot(`${players.length} here. Add your name on the tablet, or scan the code.`),
  ];
}

// What the night will be like: a tile for every round.
const PICKED = { captains: "picked by captains", random: "picked at random" };
function plan() {
  const { plan: rounds, kinds, teams: called, teams_by } = tv.night;
  const words = kinds.length === 5 ? "Every kind of match" : `Only ${kinds.join(", ").replace(/, ([^,]*)$/, " and $1")}`;
  return [
    top("Tonight"),
    h("section", { class: "nt-plan" },
      h("div", { class: "nt-tiles", style: `--cols:${rounds.length > 10 ? Math.ceil(rounds.length / 2) : Math.max(rounds.length, 5)}` }, ...rounds.map((group, i) =>
        h("div", { class: group ? "group" : "" }, h("b", {}, String(i + 1)), h("span", {}, group ? "Group game" : "Challenges")))),
      h("p", {}, words), h("p", {}, `${called.length} teams, ${PICKED[teams_by]}`)),
    foot("Then the final: the best of each team, for the trophy."),
  ];
}

function captains() {
  const { up } = tv.show, { teams: called } = tv.night;
  return [
    top("The captains"),
    big(h("p", {}, "Leading the teams tonight"), panels(tv.night.captains.map((player, t) =>
      (t < up ? { words: name(player), team: t, under: called[t], extra: bump(`c${t}`) } : blank(t === up))), { tall: 0, most: 16 })),
    foot(),
  ];
}

function draft() {
  const { captains: chosen, picking, players } = tv.night;
  const pool = players.filter((p) => p.team === null).map((p) => p.name);
  const size = fit(pool, 92, 17, { most: 8, gap: 3, line: 1.75 });
  return [
    top(`The draft · ${name(chosen[picking])}'s pick`),
    everyTeam(50, picking),
    h("div", { class: "nt-names", style: `font-size:${size.toFixed(2)}vh` }, ...pool.map((words) => h("span", {}, words))),
  ];
}

function teams() {
  if (tv.show) return [top("Who's with who?"), everyTeam(TEAM_VH), foot()];           // still being dealt
  return [top("Teams are set"), everyTeam(TEAM_VH), foot(tv.night.captains.length ? "Captains are in gold. " : "", "Late to the party? Add your name on the tablet.")];
}

// Every team and who's in it. tall: how much of the screen's height the names may take, in vh.
// picking: the team whose turn it is.
const TEAM_VH = 60, NAME_MOST_VH = 10, LINE = 1.16;
function everyTeam(tall, picking = null) {
  const { teams: called, players, captains: chosen, dealt } = tv.night;
  const waiting = tv.show ? dealt.slice(tv.show.up) : [];                       // teams at random: not up yet
  const everyone = called.map((_, t) => [chosen[t], ...players.map((_, i) => i).filter((i) => players[i].team === t && i !== chosen[t])]
    .filter((i) => i !== undefined && !players[i].home));
  // Everyone's place is there from the start, so nothing shrinks as the teams fill up.
  const most = Math.max(...everyone.map((them) => them.length), Math.ceil(players.length / called.length));
  const across = called.length === 2 && most > 7 ? 2 : 1, rows = Math.ceil(most / across);
  const each = ((94 - (called.length - 1) * 1.6) / called.length - 3) / across;
  const size = Math.min(tall / rows / LINE, ...players.map((p) => fit([p.name], each, 99, { most: NAME_MOST_VH })));
  return h("section", { class: "nt-teams", style: `--teams:${called.length};--cols:${across};--rows:${rows};--n:${size.toFixed(2)}vh` }, ...called.map((words, t) =>
    h("div", { class: `nt-team t${t} ${picking === t ? "on" : ""}` },
      h("h2", { class: nameSize(words) }, words),
      h("div", {}, ...everyone[t].filter((i) => !waiting.includes(i)).map((i) =>
        h("span", { class: `${i === chosen[t] ? "captain" : ""} ${bump(`p${i}`)}` }, name(i))),
      waiting[0] !== undefined && players[waiting[0]].team === t ? h("span", { "data-tumble": true }, "?") : null))));
}

// A round ---------------------------------------------------------------------------------

function call() {
  const { group_round, roller, players, round } = tv.night, judging = players.filter((p) => !p.out && !p.home).length >= 4;
  return [
    top(group_round ? "Group game" : "Challenges"),
    big(panels([{ words: name(roller), team: team(roller) }], { all: 80, most: 26, tall: 0 }), title("Come roll!", "long"),
      h("p", {}, group_round ? "Everybody plays this one" : judging ? "Everybody plays one and judges one" : "Everybody plays")),
    strip(round),
  ];
}

function groupDraw() {
  return [top("Group game"), big(sign("?", { over: "Everybody plays", under: NOTHING, tumbling: tv.night.group_games.map((g) => g.name), wide: 80 })), strip(tv.night.round)];
}

function groupGame() {
  const { pick: game, sides, teams: called } = tv.night;
  const mixed = sides.length < called.length;                     // a game for two sides, with three or four teams
  return [
    top("Group game"),
    withScores(big(sign(game.name, { under: game.rule, extra: "landed", wide: WITH_SCORES - 6 }),
      panels(sides.map((s) => ({ words: s.name, team: s.team, names: s.players.map(name) })), { all: WITH_SCORES, most: 7, word: "vs" }))),
    foot(mixed ? "This one needs two sides, so the teams mix. " : "", "Everyone on the winning side gets a point."),
  ];
}

function rest() {
  const { round, last_round, next_is_group, captains: chosen } = tv.night;
  const count = h("div", { class: "nt-count", "data-clock": "night" }, clockText("night"));
  if (inSong()) {
    return [h("div", { class: "nt-song" }, h("h1", {}, "Come sit down"), count,
      h("p", {}, chosen.length ? `${list(chosen)}, round up your teams` : "Round up your teammates"))];
  }
  const next = last_round ? "The awards, and the final" : next_is_group ? "A group game" : "Challenges";
  return [
    top("Break"),
    withScores(big(h("p", {}, "Back in"), count, h("div", { class: `nt-next ${last_round || next_is_group ? "group" : ""}` }, h("small", {}, "Next"), next),
      strip(round + 1))),
    foot("When the song plays, come back. Just got here? Add your name on the tablet."),
  ];
}

// The end -----------------------------------------------------------------------------------

function awards() {
  const award = tv.night.awards[tv.show.award], { up } = tv.show;
  const winners = () => (award.team === null ? award.players.map((player) => ({ words: name(player), team: team(player), extra: "landed" }))
    : [{ words: tv.night.teams[award.team], team: award.team, extra: "landed" }]);
  return [
    top("Awards"),
    big(sign(award.name, { over: "The award for", under: up ? award.why : NOTHING, wide: 80, most: 14 }),
      panels(up ? winners() : [blank(true)], { all: 80, most: 14, tall: 0 })),
    foot(),
  ];
}

const finalistPanels = () => tv.night.finalists.map((player) => ({ words: name(player), team: team(player) }));
const FINAL = { tall: 0, most: 17, word: "vs" };

function finalists() {
  const { up } = tv.show;
  return [
    top("The final"),
    big(h("p", {}, "The best of each team"), panels(finalistPanels().map((panel, i) =>
      (i < up ? { ...panel, extra: bump(`f${i}`) } : blank(i === up))), FINAL)),
    foot(),
  ];
}

function pickFinal() {
  return [top("The final"), big(panels(finalistPanels(), FINAL), title("What are they playing?"), h("p", {}, "The room decides. Shout it out.")), foot()];
}

function final() {
  const { pick: game } = tv.night;
  return [top("The final"), big(sign(game.name, { over: "For the trophy", under: game.rule, extra: "landed", wide: 80 }), panels(finalistPanels(), { ...FINAL, most: 13 })),
    foot("Winner takes the trophy.")];
}

function end() {
  const { champion } = tv.night;
  return [
    top(""),
    withScores(h("section", { class: "nt-big nt-crown" }, h("img", { class: "nt-trophy", src: "/static/trophy.png", alt: "" }), h("p", {}, "Game Master"),
      panels([{ words: name(champion), team: team(champion) }], { all: 60, most: 20, tall: 0 }))),
    foot(),
  ];
}
