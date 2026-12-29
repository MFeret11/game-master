// The winner card, on the machine's own screen: the reels give way to it in the same window.
//
// On the left: the name, the year and console, and the challenge. On the right, the full height
// of the card: the screenshot, with the box cover in front of its corner. A series (Mario Kart,
// Halo...) lists its games on the left instead, and its year, console and challenge go under a
// smaller screenshot. It shows the highlighted game's art, year and console. A series with one
// game (Hockey; Power Stone in a four-player format) names that game, with no list.
//
// Once the game is on its way, startingCard() has the screen until the game's window covers it.

import { controllerCount } from "/static/shared/controllers.js";
import { h } from "/static/shared/live.js";
import { sounds } from "/static/shared/sounds.js";
import { countdownText, padsNeeded, padsReady } from "/static/roulette/countdown.js";
import { formatOf } from "/static/roulette/rules.js";
import { chosen, machine, versions, won } from "/static/roulette/state.js";

const QUIT_TEXT = "To quit: center button + Start";   // Batocera's Hotkey + Start; gm-chain then brings the cabinet back
const LONG_TITLE = 22;           // characters: a longer name is set smaller, so it keeps to two or three lines
const SHUFFLE_MS = 1400, SHUFFLE_STEP_MS = 90;   // picking one of a series at random: how long it flickers

// The screen takes the console's colors: [main, second], by Batocera system.
const CONSOLE_COLORS = {
  gamecube: ["#5b4fd6", "#2a2170"], n64: ["#2f5bd0", "#c0182e"], wii: ["#5fb4e0", "#9aa7b3"],
  ps2: ["#1f44b0", "#0b1440"], psx: ["#8a929c", "#3b4250"], xbox: ["#3fa535", "#123d10"],
  dreamcast: ["#f07018", "#5a2408"], saturn: ["#3b46a8", "#151a40"], snes: ["#7a68c0", "#9a9aa8"],
  nes: ["#c8102e", "#555555"], naomi: ["#c0207e", "#3a0a5a"], fbneo: ["#c0207e", "#3a0a5a"],
  ports: ["#3a78b8", "#16283c"], windows: ["#3a78b8", "#16283c"], neogeocd: ["#b08a20", "#1a1a1a"],
};
const PLAIN_COLORS = ["#5e2a70", "#2a1530"];   // a console we don't know

// Consoles whose buttons don't match the pads' labels. Batocera's GameCube
// "alternative mappings" put the buttons by position, so the game's B is the pad's X.
const CONSOLE_BUTTONS = {
  gamecube: "GameCube: when it says B, press X",
};

export function winnerCard() {
  return h("div", { class: "rl-screen", style: colors() }, h("div", { class: "rl-winner-card" }, ...contents()));
}

// A few seconds pass before the game's own window is up, and everyone is looking at the TV. So the
// game takes over all of it: its picture, how it's won, who has a controller, and how to quit.
// The box swells and a light sweeps along, so it never looks stuck.
export function startingCard() {
  const game = chosen(), shot = game.image || won().image, cover = game.box || shot, rule = game.rule || won().rule;
  return h("div", { class: "rl-starting", style: colors() },
    shot ? h("img", { class: "rl-starting-back", src: shot, alt: "", decoding: "sync" }) : null,
    h("div", { class: "rl-starting-main" },
      cover ? h("img", { class: "rl-starting-box", src: cover, alt: "", decoding: "sync" }) : null,
      h("div", { class: "rl-starting-words" },
        h("p", { class: "rl-sub" }, "Starting"),
        h("h2", { class: game.name.length > LONG_TITLE ? "long" : "" }, ...wholeWords(game.name)),
        h("div", { class: "rl-sweep" }),
        rule ? h("p", { class: "rl-starting-rule" }, rule) : null,
        buttonsLine(),
        padLights())),
    h("p", { class: "rl-quit" }, QUIT_TEXT));
}

// One light for each controller the game needs, or more if more are on.
function padLights() {
  const on = controllerCount(), lights = Math.max(on, padsNeeded());
  return h("div", { class: "rl-pad-lights" },
    ...Array.from({ length: lights }, (_, i) => h("span", { class: i < on ? "on" : "" }, String(i + 1))));
}

function colors() {
  const [main, second] = CONSOLE_COLORS[chosen().system] || PLAIN_COLORS;
  return `--screen-a: ${main}; --screen-b: ${second};`;
}

function contents() {
  const game = won(), list = versions(), series = list.length > 1;
  const name = list.length === 1 ? list[0].name : game.name;
  const facts = h("div", { class: "rl-card-details" }, ...details());
  const buttons = buttonsLine();
  return [
    h("div", { class: `rl-card-main ${series ? "series" : ""}` },
      h("div", { class: "rl-card-info" },
        h("p", { class: "rl-sub" }, machine.winSpun ? "Jackpot" : "Your pick"),
        h("h2", { class: name.length > LONG_TITLE ? "long" : "" }, ...wholeWords(name)),
        series ? h("ul", { class: "rl-versions" }, ...list.map((v, i) =>
          h("li", { class: i === machine.version ? "focus" : "" }, v.name))) : facts,
        // A series' right side is full, so its buttons go under the list. Any other card's go
        // across it, above the footer.
        series ? buttons : null),
      h("div", { class: "rl-art" }, art(), series ? facts : null)),
    series ? null : buttons,
    // Its own row along the bottom, so a long list can't push it off the screen.
    h("div", { class: "rl-card-foot" },
      h("p", { class: `rl-pads ${padsReady() ? "ready" : ""}` }, padsText()),
      // How to quit goes here because the card is the last thing everyone sees before the game.
      machine.canPlay ? h("p", { class: "rl-quit" }, QUIT_TEXT) : null,
      countdownText() ? h("p", { class: "rl-count" }, countdownText()) : null),
  ].filter(Boolean);
}

// The year and console, the challenge, how long it takes, what to play. A series' game has its
// own (howto.yaml), else its series'.
function details() {
  const game = chosen(), of = (what) => game[what] || won()[what], challenge = formatOf(machine.format);
  return [
    h("div", { class: "rl-card-meta" }, game.year ? h("span", { class: "rl-year" }, game.year) : null, consoleLine(game)),
    h("p", { class: "rl-challenge" }, `${challenge.name} · ${challenge.note}`),
    of("minutes") || of("easy") ? h("p", { class: "rl-facts" },
      of("minutes") ? h("span", {}, `About ${of("minutes")} min`) : null,
      of("easy") ? h("span", { class: "rl-easy" }, "Easy to pick up") : null) : null,
    of("rule") ? h("p", { class: "rl-rule" }, of("rule")) : null,
  ];
}

// The console it runs on: the Batocera theme's logo, or its name where there is none.
function consoleLine(game) {
  if (!game.console) return null;
  return h("p", { class: "rl-console" }, game.logo ? h("img", { src: game.logo, alt: game.console }) : h("span", {}, game.console));
}

function art() {
  const game = chosen(), shot = game.image || won().image;
  if (!shot) return null;
  return h("div", { class: "rl-art-frame" },
    h("img", { class: "rl-shot", src: shot, alt: "", decoding: "sync" }),   // preloaded: up with the card, not a moment later
    game.box ? h("img", { class: "rl-box", src: game.box, alt: "", decoding: "sync" }) : null);
}

// The buttons, for people who don't play much: the game's own line, where they trip people up
// (howto.yaml controls), then the console's.
function buttonsLine() {
  const words = [chosen().controls || won().controls, CONSOLE_BUTTONS[chosen().system]].filter(Boolean);
  return words.length ? h("div", { class: "rl-controls" }, h("p", {}, words.join("   ·   "))) : null;
}

// A name as words, with any hyphenated word (a year like 20-03) kept whole, since
// the browser would break the line at its hyphen.
const wholeWords = (name) => name.split(/( )/).map((w) => (w.includes("-") ? h("span", { class: "whole" }, w) : w));

function padsText() {
  const n = controllerCount(), need = padsNeeded();
  if (n >= need) return `✓ ${n} controller${n === 1 ? "" : "s"} on`;
  return `${n} of ${need} controllers on`;   // short, to share its row; the popup says how to turn one on
}

// Changing it while it's up ------------------------------------------------------------

// New words in the same card: drawing it afresh would replay its entrance. Its colors fade to
// the new game's, and a long list scrolls to the highlighted one.
export function refillCard() {
  document.querySelector(".rl-winner-card")?.replaceChildren(...contents());
  document.querySelector(".rl-screen")?.setAttribute("style", colors());
  showHighlighted();
}

export function showHighlighted() {
  const list = document.querySelector(".rl-versions");
  const item = /** @type {HTMLElement} */ (list?.querySelector("li.focus"));
  if (item) list.scrollTop = Math.max(0, item.offsetTop + item.offsetHeight - list.clientHeight);
}

// A controller came or went.
export function showPads() {
  const line = document.querySelector(".rl-pads");
  if (!line) return;
  line.textContent = padsText();
  line.classList.toggle("ready", padsReady());
}

// Fetch a game's pictures before its card opens, and those of a series' games, so nothing
// pops in late.
export function preloadCard(game) {
  for (const g of [game, ...(game.versions || [])]) {
    for (const src of [g.image, g.box, g.logo]) if (src) new Image().src = src;
  }
}

// The players can't agree which of a series: flicker through its games, land on one, then call landed().
export function shuffleVersions(landed) {
  const count = versions().length, target = Math.floor(Math.random() * count);
  const steps = Math.max(count, Math.round(SHUFFLE_MS / SHUFFLE_STEP_MS));
  let step = 0;
  machine.shuffling = true;
  const tick = () => {
    step += 1;
    machine.version = step >= steps ? target : (machine.version + 1) % count;
    if (step < steps) {
      refillCard();
      sounds.move();
      setTimeout(tick, SHUFFLE_STEP_MS + step * 4);   // slows as it goes
      return;
    }
    machine.shuffling = false;
    sounds.lockIn();
    landed();
  };
  setTimeout(tick, SHUFFLE_STEP_MS);
}
