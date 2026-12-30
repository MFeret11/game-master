// The People tab: who's here, who sits out, who went home. Any time of the night.

import { h } from "/static/shared/live.js";
import { ask } from "/static/shared/ask.js";
import { act, button, field, head, tablet } from "/static/night/tablet.js";

export function peopleTab() {
  const { players } = tablet.night;
  return [
    ...head(`${players.length} people`, "Skip a round, no questions asked: they're back in the next one. Going home keeps their points."),
    nameForm(),
    h("div", { class: "rm-list" }, ...players.map(person)),
  ];
}

function person(p, player) {
  const toggle = (words, action, on) => button(words, () => act(action, { player, at: null }), { class: "act", "aria-pressed": String(on) });
  return h("div", {},
    button(p.name, () => change(player), { class: `who ${p.team === null ? "" : `t${p.team}`} ${p.home ? "off" : ""}` }),
    p.home ? null : toggle(p.skip ? "Skipping next" : "Skip a round", "skip_round", p.skip),
    toggle(p.home ? "Went home" : "Going home", "go_home", p.home));
}

// Also on the Now tab, before the first round.
export function nameForm() {
  const add = async (e) => {
    e.preventDefault();
    // Empty at once, for the next name; back in the box if this one was refused.
    const typed = field("newname").value;
    field("newname").value = "";
    field("newname").focus();
    if (!await act("add_player", { name: typed, at: null }) && !field("newname")?.value) field("newname").value = typed;
  };
  return h("form", { class: "rm-form", onsubmit: add }, h("div", { class: "line" },
    h("input", { type: "text", id: "newname", maxlength: 14, placeholder: "Name", "aria-label": "Name", autocomplete: "off" }),
    h("button", { type: "submit" }, "Add")));
}

// A tap on someone's name.
async function change(player) {
  const { players, teams, phase } = tablet.night, them = players[player];
  const moves = them.team === null ? [] : teams.flatMap((called, team) => (team === them.team ? [] : [{ label: `Move to ${called}`, value: team }]));
  const what = await ask(them.name, [
    { label: "Never mind", value: null },
    { label: "Change the name", value: "name" },
    ...moves,
    ...(["lobby", "plan"].includes(phase) ? [{ label: "Remove", value: "remove", kind: "bad" }] : []),
  ]);
  if (what === null) return;
  if (what === "remove") return act("remove_player", { player });
  if (what !== "name") return act("move_player", { player, team: what, at: null });
  const to = prompt("Name", them.name);
  if (to && to.trim() !== them.name) act("rename_player", { player, name: to, at: null });
}
