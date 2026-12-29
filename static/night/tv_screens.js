// The TV's screens, one per phase of the night. They only draw what tv_state.js holds.

import { h, nameSize } from "/static/shared/live.js";
import { clockText, inSong } from "/static/night/tv_clock.js";
import { big, blank, bump, foot, plate, title, top, versus, withScores } from "/static/night/tv_pieces.js";
import { list, name, team, tv } from "/static/night/tv_state.js";
import { spotlight, wave, waveName } from "/static/night/tv_wave.js";

const CROWD = 24;                // more names than this in the lobby are set smaller
const NOTHING = "\u00a0";        // a line that keeps its height

export const SCREENS = {
  lobby, captains, draft, teams, call, group: groupDraw, group_play: groupGame,
  games: wave, veto: wave, names: wave, ready: wave, play: () => (tv.night.spot ? spotlight() : wave()),
  rest, awards, finalists, final_pick: pickFinal, final_play: final, end,
};

// Before the first round ------------------------------------------------------------------

function lobby() {
  const { players, captains: chosen, teams: called } = tv.night;
  const names = h("div", { class: `nt-names ${players.length > CROWD ? "many" : ""}` }, ...players.map((p, i) =>
    h("span", { class: `${chosen.includes(i) ? "captain" : ""} ${bump(`p${i}`)}` }, p.name)));
  return [
    top("Who's here"),
    h("section", { class: "nt-lobby" }, players.length ? names : big(h("p", {}, "Nobody yet. Be the first!")),
      h("aside", { class: "nt-join" }, h("img", { src: "/qr.svg", alt: "QR code for this party's page" }), "Scan to join",
        h("small", {}, tv.joinUrl.replace(/^https?:\/\/|\/$/g, "")))),
    foot(`${players.length} here, ${called.length} teams. Add your name on the tablet, or scan the code.`),
  ];
}

function captains() {
  const { up } = tv.show;
  return [
    top("The captains"),
    big(h("p", {}, "Leading the teams tonight"),
      versus(tv.night.captains.map((player, t) => (t < up ? plate(name(player), t, bump(`c${t}`)) : blank(t === up))), "")),
    foot(),
  ];
}

function draft() {
  const { captains: chosen, picking, players } = tv.night;
  const pool = players.filter((p) => p.team === null);
  return [
    top(`The draft · ${name(chosen[picking])}'s pick`),
    everyTeam(picking),
    h("div", { class: "nt-names nt-pool" }, ...pool.map((p) => h("span", {}, p.name))),
  ];
}

function teams() {
  return [top("Teams are set"), everyTeam(), foot(`${tv.night.rounds} rounds. Late to the party? Add your name on the tablet.`)];
}

// Every team and who's in it; picking: the one whose turn it is.
function everyTeam(picking = null) {
  const { teams: called, players, captains: chosen } = tv.night;
  const wide = called.length > 2, fits = wide ? 7 : 14;           // names on a team before they're set smaller
  const members = (t) => [chosen[t], ...players.map((_, i) => i).filter((i) => players[i].team === t && i !== chosen[t])]
    .filter((i) => i !== undefined && !players[i].home);
  return h("section", { class: "nt-teams", style: `--teams:${called.length};--cols:${wide ? 1 : 2}` }, ...called.map((words, t) =>
    h("div", { class: `nt-team t${t} ${picking === t ? "on" : ""} ${members(t).length > fits ? "many" : ""}` },
      h("h2", { class: nameSize(words) }, words),
      h("div", {}, ...members(t).map((i) =>
        h("span", { class: bump(`p${i}`) }, name(i), i === chosen[t] ? h("small", {}, " captain") : null))))));
}

// A round ---------------------------------------------------------------------------------

function call() {
  const { group_round, roller } = tv.night;
  return [
    top(group_round ? "Group game" : `Challenges · ${waveName()}`),
    big(h("p", {}, group_round ? "Everybody plays this one" : "Everybody gets one"), title(`${name(roller)}, come roll`)),
    foot(),
  ];
}

function groupDraw() {
  return [top("Group game"), big(h("h1", { class: "long", "data-tumble": true }, "?"), h("p", {}, NOTHING)), foot()];
}

function groupGame() {
  const { pick: game, sides, teams: called } = tv.night;
  const mixed = sides.length < called.length;                     // a game for two sides, with three or four teams
  const halves = () => h("div", { class: "nt-halves" }, ...sides.map((s) => h("div", {}, h("b", {}, s.name), s.players.map(name).join(", "))));
  return [
    top("Group game"),
    withScores(big(title(game.name, "landed"), h("p", {}, game.rule),
      mixed && called.length === 3 ? halves() : versus(sides.map((s) => plate(s.name, s.team))))),
    foot(mixed ? "This one needs two sides, so the teams mix. " : "", "Everyone on the winning side gets a point."),
  ];
}

function rest() {
  const count = h("div", { class: "nt-count", "data-clock": "night" }, clockText("night"));
  if (inSong()) {
    return [top(""), big(title("Come sit down"), count, h("p", {}, `${list(tv.night.captains)}, round up your teams`)), foot()];
  }
  const next = tv.night.last_round ? "awards, and the final" : tv.night.next_is_group ? "a group game" : "challenges";
  return [
    top("Break"),
    withScores(big(h("p", {}, "Back in"), count, h("p", {}, `Next: ${next}`))),
    foot("When the song plays, come back. Just got here? Add your name on the tablet."),
  ];
}

// The end -----------------------------------------------------------------------------------

function awards() {
  const award = tv.night.awards[tv.show.award], { up } = tv.show;
  const winners = () => (award.team === null ? award.players.map((player) => plate(name(player), team(player), "landed"))
    : [plate(tv.night.teams[award.team], award.team, "landed")]);
  return [
    top("Awards"),
    big(h("p", {}, "The award for"), title(award.name, "long"), versus(up ? winners() : [blank(true)], ""),
      h("p", {}, up ? award.why : NOTHING)),
    foot(),
  ];
}

const finalistPlates = () => tv.night.finalists.map((player) => plate(name(player), team(player)));

function finalists() {
  const { up } = tv.show;
  return [
    top("The final"),
    big(h("p", {}, "The best of each team"), versus(tv.night.finalists.map((player, i) =>
      (i < up ? plate(name(player), team(player), bump(`f${i}`)) : blank(i === up))), "")),
    foot(),
  ];
}

function pickFinal() {
  return [top("The final"), big(versus(finalistPlates(), ""), title("What are they playing?"), h("p", {}, "The room decides. Shout it out.")), foot()];
}

function final() {
  const { pick: game } = tv.night;
  return [top("The final"), big(title(game.name, "landed"), h("p", {}, game.rule), versus(finalistPlates())), foot("Winner takes the trophy.")];
}

function end() {
  return [
    top(""),
    withScores(big(h("img", { class: "nt-trophy", src: "/static/trophy.png", alt: "" }), h("p", {}, "Game Master"), title(name(tv.night.champion)))),
    foot(),
  ];
}
