// The Games tab: what's left in the hat, and putting in one more.

import { h } from "/static/shared/live.js";
import { newNight } from "/static/night/now_tab.js";
import { act, alt, button, field, head, open, tablet } from "/static/night/tablet.js";
import { toast } from "/static/shared/toast.js";

const KINDS = ["1v1", "2v2", "3v3", "2v2v2", "free-for-all"];   // as in gamemaster/night/draw.py

const adding = { kinds: ["1v1"], judged: false, group: false };   // the new game's form, kept while it's filled in

export function gamesTab() {
  const { challenges, group_games } = tablet.night;
  const row = (g, words) => h("div", { class: g.used ? "off" : "" },
    h("span", { class: "game" }, g.name), h("small", {}, g.used ? "played" : words));
  return [
    ...head(`${challenges.filter((g) => !g.used).length} challenges left`, "A game leaves the hat once it's played. Add your own:"),
    form(),
    h("div", { class: "rm-list" },
      ...challenges.map((g) => row(g, g.play.join(", "))),
      ...group_games.map((g) => row(g, "whole room"))),
    alt("Start a new night", newNight),
  ];
}

function form() {
  const add = async (e) => {
    e.preventDefault();
    const game = { name: field("newgame").value, rule: field("newrule").value, play: adding.kinds, judged: adding.judged, group: adding.group };
    if (!await act("add_game", { ...game, at: null })) return;
    field("newgame").value = field("newrule").value = "";
    toast("It's in the hat.");
  };
  const box = (id, maxlength, placeholder, label) =>
    h("input", { type: "text", id, maxlength, placeholder, "aria-label": label, autocomplete: "off" });
  const chip = (words, on, flip) => button(words, () => open(flip), { "aria-pressed": String(on) });
  const kind = (k) => chip(k, adding.kinds.includes(k), () => {
    adding.kinds = adding.kinds.includes(k) ? adding.kinds.filter((other) => other !== k) : [...adding.kinds, k];
  });
  return h("form", { class: "rm-form", onsubmit: add },
    box("newgame", 28, "What's it called?", "Game's name"),
    box("newrule", 60, "One sentence: how do you win?", "Rule"),
    h("div", { class: "rm-chips" },
      chip("Whole room", adding.group, () => { adding.group = !adding.group; }),
      ...(adding.group ? [] : [...KINDS.map(kind), chip("Judged", adding.judged, () => { adding.judged = !adding.judged; })])),
    h("div", { class: "line" }, h("button", { type: "submit", class: "wide" }, "Put it in the hat")));
}
