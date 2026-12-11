// Phone buzzers on each team, for the TV's setup screens: a badge next to each
// team ("2 phones") that pops, with a sound, when someone joins.
//
// The server sends {"type": "phones", "jeopardy": {"1": 2}, "survey": {...}}
// whenever a phone picks a team, switches, or drops off (see app.py).

import { h } from "/static/live.js";
import { sounds } from "/static/sounds.js";

let counts = {};          // this game's counts: team number -> phones
let seen = false;         // the first message only sets the counts, no pops

const label = (n) => (n === 1 ? "1 phone" : `${n} phones`);

// The badge for one team. Pages put it in their team boxes; it stays up to date.
export function phoneBadge(team) {
  const n = counts[team] || 0;
  return h("span", { class: `phones${n ? "" : " none"}`, "data-phones-team": team }, n ? `📱 ${label(n)}` : "no phones yet");
}

// A "phones" message for this game. Returns the teams that just gained a phone.
export function phonesChanged(msg, game) {
  const now = Object.fromEntries(Object.entries(msg[game] || {}).map(([t, n]) => [Number(t), n]));
  const joined = seen ? Object.keys(now).map(Number).filter((t) => now[t] > (counts[t] || 0)) : [];
  counts = now;
  seen = true;
  for (const el of document.querySelectorAll("[data-phones-team]")) {
    const team = Number(el.dataset.phonesTeam);
    el.replaceWith(phoneBadge(team));
  }
  for (const team of joined) {
    const el = document.querySelector(`[data-phones-team="${team}"]`);
    el?.classList.add("pop");
  }
  if (joined.length) sounds.lockIn();
  return joined;
}
