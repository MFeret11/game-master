// What every Game Master game shares on screen: the GAMEMASTER name over the
// game's own logo, and the winner's screen with the party's trophy.
//
// The trophy picture (static/trophy.png) is drawn by tools/trophy_art.py from the
// same drawing as the one on the Challenge Casino cabinet (TROPHY in cabinet.js).

import { h } from "/static/live.js";

// The small GAMEMASTER sign that sits above a game's logo in its score bar (one
// word, as on the title screen, the menu art and the casino cabinet).
export const gmMark = () => h("span", { class: "gm-mark" }, "GAMEMASTER");

// The host's buttons and hints (.jp-controls) fade away after this long with no
// mouse, keyboard or judge's controller (gamepad.js sends gm-judge-press; moving
// its cursor also moves the focus, so focusin counts too), and come back on the
// next touch. The styles are in styles.css (body.idle).
const IDLE_MS = 6000;
let idleTimer = 0;
function awake() {
  document.body.classList.remove("idle");
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => document.body.classList.add("idle"), IDLE_MS);
}
for (const event of ["pointermove", "pointerdown", "keydown", "focusin", "wheel", "gm-judge-press"]) {
  addEventListener(event, awake, { passive: true, capture: true });
}
awake();

// The score bar's logo: GAMEMASTER, then the game's name (one line per item in lines).
export const gameLogo = (...lines) =>
  h("div", { class: "jp-logo" }, gmMark(),
    h("span", { class: "jp-logo-name" }, ...lines.flatMap((line, i) => (i ? [h("br"), line] : [line]))));

// The end of a game: the trophy, who won, and everyone's final score.
// winners: the winning teams ({team, name}); label: e.g. "Peril champions"; scores: one line of text.
export function winnerScreen(winners, label, scores) {
  const tie = winners.length > 1;
  return h("div", { class: "jp-center gm-winner" },
    h("img", { class: "gm-trophy", src: "/static/trophy.png", alt: "" }),
    h("div", { class: "jp-label" }, tie ? "It's a tie!" : label),
    h("h1", { class: `jp-big-title ${tie ? "" : `team-${winners[0].team}`}` }, winners.map((t) => t.name).join(" & ")),
    h("p", { class: "jp-muted big" }, scores));
}
