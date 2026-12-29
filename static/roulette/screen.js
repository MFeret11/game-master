// The whole picture: the cabinet, with the reels or the winner card in its screen, and the
// button help printed along its front.
//
// The cabinet itself is thousands of shapes (every star behind it is one), so it's drawn once.
// After that a button only changes what's in its screen.

import { h } from "/static/shared/live.js";
import { cabinet, HELP } from "/static/roulette/cabinet.js";
import { showHighlighted, startingCard, winnerCard } from "/static/roulette/card.js";
import { freshNote } from "/static/roulette/popups.js";
import { paintReel } from "/static/roulette/reels.js";
import { activeReel, machine, versions } from "/static/roulette/state.js";

const main = document.getElementById("main"), help = document.getElementById("help"), toastBox = document.getElementById("toast");
help.style.setProperty("--help-x", String(HELP[0]));   // the cabinet's front strip: its middle, not the TV's
help.style.setProperty("--help-w", String(HELP[2]));

const drawing = cabinet(h), glass = drawing.querySelector(".rl-cab-screen");
const notes = h("div");            // over the cabinet: starting fresh

// leaving: B was pressed once on the first reel, and once more leaves.
export function draw(leaving = false) {
  if (!machine.categories.length) return drawEmpty();
  if (!drawing.isConnected) main.replaceChildren(drawing, notes);
  const card = machine.winner !== null;
  document.body.classList.toggle("starting", machine.starting);
  glass.replaceChildren(machine.starting ? startingCard() : card ? winnerCard()
    : h("div", { class: "rl-reels" }, ...[0, 1, 2].map(reelBox)));
  notes.replaceChildren(...(card || machine.spinning ? [] : freshNote()));
  if (card) showHighlighted();
  else machine.reels.forEach((_, k) => paintReel(k));
  drawHelp(leaving);
}

function drawEmpty() {
  main.replaceChildren(h("div", { class: "rl-empty" },
    h("h1", {}, "No challenge games yet"),
    h("p", {}, "Set GM_CHALLENGES to a folder with one subfolder per kind of game.")));
  say("B Quit");
}

function reelBox(k) {
  const { reels, active } = machine;
  // A reel is decided once the reel after it is filled; the reel in use never is,
  // since its names are being looked through again.
  const state = k === active ? "active" : !reels[k] ? "empty" : reels[k + 1] ? "decided" : "";
  return h("div", { class: `rl-reel ${state}`, "data-reel": k },
    h("div", { class: "rl-reel-rows" }, reels[k] ? null
      : h("div", { class: "rl-row in-bar", style: "top: calc(var(--row) * 2)" }, h("span", {}, "?"))),
    h("div", { class: "rl-bar" }), h("div", { class: "rl-arrow l" }), h("div", { class: "rl-arrow r" }));
}

// The button help --------------------------------------------------------------------------

export function say(words) {
  help.textContent = words;
}

function drawHelp(leaving) {
  const { reels, active, canPlay } = machine;
  const toCategories = reels[1] && active !== 1 ? "   Y Categories" : "";
  if (machine.spinning || machine.starting) return say("");
  if (machine.winner !== null) {
    const choose = versions().length > 1 ? "↑↓ Choose   X Random   " : "";
    return say(`${choose}${canPlay ? "A Play now   " : ""}B Back to the reel${toCategories}`);
  }
  if (leaving) return say("Press B again to leave");
  const sides = `${reels[active - 1] ? "←" : ""}${reels[active + 1] ? "→" : ""}`;
  const before = `↑↓ Look   ${sides ? `${sides} Reels   ` : ""}A Pick this one`;
  const after = `${active ? "B Back a reel" : "B Quit"}${toCategories}`;
  const { pulled, kind } = activeReel(), left = machine.respins[kind];
  if (pulled && !left) return say(`${before}   ${after}`);
  // The pull is the big lit middle of the cabinet's front strip, and the other buttons go
  // small on either side of it.
  help.replaceChildren(h("span", { class: "rl-help-side" }, before),
    h("span", { class: "rl-help-pull" }, h("b", {}, "X"), pulled ? "Pull again" : "Pull the arm", pulled ? h("small", {}, `${left} left`) : null),
    h("span", { class: "rl-help-side" }, after));
}

// A line over the picture, for a moment ------------------------------------------------------

let toastTimer = null;
export function toast(words, ms = 2500) {
  toastBox.textContent = words;
  toastBox.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toastBox.classList.remove("show"), ms);
}
