// The tablet's Games tab: what there is to play, what's short, and adding or changing a game.

import { ask } from "/static/shared/ask.js";
import { h } from "/static/shared/live.js";
import { SIZE_WORDS, minutes } from "/static/shelf/boxes.js";
import { btn, redraw, send, tablet, tell } from "/static/shelf/host_state.js";

const WHO = ["room", "1v1", "2v2", "3v3"];
const TIMERS = [0, 30, 60, 120, 180, 300];

/** The game being typed in. was: its name on the list, or null for a new one.
 * @type {{ was: string | null, name: string, rule: string, who: string[], needs: string, nothing: boolean, seconds: number, judged: boolean, finale: boolean, opens: string } | null} */
let form = null;

/** @param {import("/static/shared/types").ShelfGame} [game] */
function edit(game) {
  form = game ? { ...game, was: game.name, needs: (game.needs || []).join("\n"), nothing: game.needs?.length === 0, seconds: game.seconds || 0, who: [...game.who] }
    : { was: null, name: "", rule: "", who: [], needs: "", nothing: false, seconds: 0, judged: false, finale: false, opens: "" };
  redraw();
  scrollTo(0, 0);
}

export function games() {
  if (form) return editing();
  const { games: all, off, picked, played } = tablet.shelf;
  const has = (test) => all.filter(test).length;
  const sizes = WHO.map((w) => `${has((g) => !g.finale && g.who.includes(w))} ${w === "room" ? "whole-room" : w}`).join(", ");
  const blank = has((g) => !g.needs);
  return [
    btn("Add a game", () => edit(), "big main"),
    h("p", { class: "quiet" }, `${all.length} games: ${sizes}, and ${has((g) => g.finale)} kept for the playoffs.${blank ? ` ${blank} still need their supplies filled in.` : ""}`),
    h("p", {}, "Tap Pick on what you'd like to play. The TV draws the picked games first."),
    h("div", {}, ...[...all].sort((a, b) => a.name.localeCompare(b.name)).map((game) => {
      const left = off.includes(game.name), done = played.includes(game.name), wanted = picked.includes(game.name);
      const about = [game.finale ? "Playoffs" : game.who.map((w) => SIZE_WORDS[w]).join(", "), game.judged && "judged", game.seconds && minutes(game.seconds), done ? "played" : left && "not tonight"];
      return h("div", { class: `game ${left || done ? "gone" : ""}` },
        h("button", { class: "open", type: "button", onclick: () => edit(game) }, h("b", {}, game.name), h("span", {}, about.filter(Boolean).join(" · "))),
        !done && btn(wanted ? "♥ Picked" : "Pick", () => send("pick", { game: game.name, on: !wanted }), "", { "aria-pressed": String(wanted) }),
        done ? btn("Play again", () => send("play_again", { game: game.name })) : btn(left ? "Put on the shelf" : "Not tonight", () => send("leave_off", { game: game.name, on: !left })));
    })),
  ];
}

const chosen = (yes) => ({ "aria-pressed": String(yes) });
const flip = (change) => () => { change(); redraw(); };

function editing() {
  const { shelf } = tablet, box = (key) => ({ value: form[key], oninput: (e) => { form[key] = e.target.value; }, autocomplete: "off" });
  const needs = /** @type {HTMLTextAreaElement} */ (h("textarea", { id: "needs", placeholder: "One thing per line, like: 1 balloon each", oninput: (e) => { form.needs = e.target.value; } }));
  needs.value = form.needs;
  const timers = TIMERS.includes(form.seconds) ? TIMERS : [...TIMERS, form.seconds].sort((a, b) => a - b);
  return [
    h("h2", {}, form.was ? `Change ${form.was}` : "A new game"),
    h("label", {}, "Name", h("input", { id: "game-name", maxlength: 28, ...box("name") })),
    h("label", {}, "The rule, in a sentence", h("input", { id: "game-rule", maxlength: 80, ...box("rule") })),
    h("h3", {}, "Who can play? Pick all that work"),
    h("div", { class: "line" }, ...WHO.map((w) => btn(SIZE_WORDS[w], flip(() => { form.who = form.who.includes(w) ? form.who.filter((x) => x !== w) : [...form.who, w]; }), "", chosen(form.who.includes(w))))),
    h("h3", {}, "What does it need?"),
    !form.nothing && needs,
    h("div", { class: "line" }, btn("Nothing but people", flip(() => { form.nothing = !form.nothing; }), "", chosen(form.nothing))),
    h("h3", {}, "Timer"),
    h("div", { class: "line" }, ...timers.map((s) => btn(s ? minutes(s) : "None", flip(() => { form.seconds = s; }), "", chosen(form.seconds === s)))),
    h("div", { class: "line" }, btn("Someone has to judge it", flip(() => { form.judged = !form.judged; }), "", chosen(form.judged)),
      btn("Keep it for the playoffs", flip(() => { form.finale = !form.finale; }), "", chosen(form.finale))),
    form.finale && h("p", { class: "quiet" }, "The playoffs are one-on-one, so it needs a clear winner. It won't be drawn before that."),
    h("div", { class: "line" }, btn("Save", save, "big main grow"), btn("Never mind", flip(() => { form = null; }), "big")),
    form.was && shelf.games.length > 1 && btn("Remove this game", remove, "ghost"),
  ];
}

async function save() {
  const lines = form.needs.split("\n").map((line) => line.trim()).filter(Boolean);
  const game = { name: form.name, rule: form.rule, who: form.who, needs: form.nothing ? [] : lines.length ? lines : null,
    seconds: form.seconds || null, judged: form.judged, finale: form.finale, opens: form.opens };
  if (await tell("/api/shelf/game", { game, old_name: form.was })) { form = null; redraw(); }
}

async function remove() {
  const name = form.was;
  if (!await ask(`Remove ${name} for good?`, [{ label: "Keep it", value: false }, { label: "Remove it", value: true, kind: "bad" }])) return;
  if (await tell("/api/shelf/game/remove", { name })) { form = null; redraw(); }
}
