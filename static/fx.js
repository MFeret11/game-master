// Big-moment takeovers for the TV: loud on purpose, like a bowling alley scoreboard.
//
// The everyday screens stay plain. These play over them for a second or two
// when something happens: a buzz, a right or wrong answer, nobody knowing,
// Final Peril, the champions. They never block a click or a key, and only
// one plays at a time (a new one replaces the old). Pages can ask showing()
// and justEnded() to ignore presses meant to wave one away, and dismiss() ends one early.
//
// With "reduce motion" turned on, they show as a still card with no shaking,
// spinning or confetti.

import { h } from "/static/live.js";

const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const layer = document.body.appendChild(h("div", { class: "fx-layer", "aria-hidden": "true" }));
const pick = (list) => list[Math.floor(Math.random() * list.length)];
const money = (n) => `$${Math.abs(n).toLocaleString()}`;

// What the screen shouts. Picked at random so it doesn't get old.
const WORDS = {
  right: ["Nailed it", "Strike!", "Correct!", "Boom", "Yes!", "Big brain"],
  wrong: ["Nope", "Gutter ball", "Oof", "Wrong!", "Swing and a miss"],
  // Right answers in a row by one team, in bowling terms.
  streak: { 3: "Turkey!", 4: "Hambone!" },
  longStreak: "On fire!",
};

const TIMING = { strike: 1300, doubleTrouble: 2000, buzz: 1100, right: 1700, wrong: 1600, nobody: 2400, final: 2200, champion: 4200 };

// A press meant to wave a takeover away can land just as it ends by itself, or be a
// double press: for this long after one is gone, justEnded() is still true.
const AFTER_MS = 600;
let endedAt = -Infinity;

let clearTimer = null;
function show(kind, team, ms, ...children) {
  clearTimeout(clearTimer);
  const card = h("div", { class: `fx fx-${kind}${team ? ` team-${team}` : ""}` }, ...children);
  layer.replaceChildren(card);
  clearTimer = setTimeout(() => {
    card.classList.add("out");
    clearTimer = setTimeout(() => {
      card.remove();
      endedAt = performance.now();
    }, 260);
  }, ms - 260);
}

export function showing() {   // fading out counts: it's still on the screen
  return !!layer.querySelector(".fx");
}

export const justEnded = () => performance.now() - endedAt < AFTER_MS;

export function dismiss() {
  clearTimeout(clearTimer);
  layer.replaceChildren();
  endedAt = performance.now();
}

// The rotating sunburst behind cheers, in two tones.
const burst = () => h("div", { class: "fx-burst" });
const slab = () => h("div", { class: "fx-slab" });

export function buzz(team, name) {
  show("buzz", team, TIMING.buzz, slab(), h("div", { class: "fx-word" }, name), h("div", { class: "fx-sub" }, "buzzed in"));
}

// amount: dollars (Peril), or text shown as it is (Household Quarrel's points).
export function right(team, name, amount, streakCount = 1, word = null) {
  word ||= WORDS.streak[streakCount] || (streakCount > 4 ? WORDS.longStreak : pick(WORDS.right));
  show("right", team, TIMING.right, burst(),
    h("div", { class: "fx-word" }, word),
    h("div", { class: "fx-amount" }, `${name} +${typeof amount === "number" ? money(amount) : amount}`));
  confetti(streakCount >= 3 ? 220 : 120);
  if (streakCount >= 3) rain(streakCount === 3 ? "🦃" : "🔥");
}

export function wrong(team, name, amount) {
  show("wrong", team, TIMING.wrong,
    h("div", { class: "fx-word" }, pick(WORDS.wrong)),
    h("div", { class: "fx-amount" }, amount ? `${name} −${money(amount)}` : name));
  shake();
}

export function nobody() {
  show("nobody", null, TIMING.nobody,
    h("div", { class: "fx-word" }, "Anyone?"),
    h("div", { class: "fx-tumbleweed" }, tumbleweed()));
}

export function doubleTrouble() {
  show("dd", null, TIMING.doubleTrouble, burst(),
    h("div", { class: "fx-word" }, "Double", h("br"), "Trouble!"));
}

// Two words dropping in letter by letter, e.g. ("Final", "Peril!").
export function final(first = "Final", second = "Peril!") {
  // Letters drop in one by one; each word is kept whole (a letter-by-letter
  // line could wrap mid-word), one word per line like "Double / Trouble!".
  let n = 0;
  const word = (text) => h("span", { class: "fx-final-word" },
    ...[...text].map((c) => h("span", { style: `animation-delay:${n++ * 55}ms` }, c)));
  show("final", null, TIMING.final, h("div", { class: "fx-word" }, word(first), h("br"), word(second)));
}

// Household Quarrel: a wrong guess. Big red X's, one per strike so far (1 to 3).
export function strike(count = 1) {
  show("strike", null, TIMING.strike,
    h("div", { class: "fx-xs" }, ...Array.from({ length: Math.max(1, Math.min(count, 3)) }, (_, i) =>
      h("span", { style: `animation-delay:${i * 90}ms` }, "✕"))));
  shake();
}

// winners: [{team, name}], more than one for a tie.
export function champion(winners) {
  const tie = winners.length > 1;
  show("champion", tie ? null : winners[0].team, TIMING.champion, burst(),
    h("img", { class: "fx-trophy", src: "/static/trophy.png", alt: "" }),   // the party's trophy (brand.js)
    h("div", { class: "fx-sub" }, tie ? "It's a tie" : "Champions"),
    h("div", { class: `fx-word${tie ? " tie" : ""}` }, ...winners.map((t) => h("div", { class: tie ? `team-${t.team}` : "" }, t.name))));
  confetti(400, 3800);
}

// The clue grows out of the board when it's picked.
export function clueOpened(el) {
  if (!reduced) el?.classList.add("fx-zoom");
}

// Pieces ------------------------------------------------------------------------

function shake() {
  if (reduced) return;
  const main = /** @type {HTMLElement} */ (document.querySelector(".jp"));
  main.classList.remove("fx-shake");
  void main.offsetWidth;   // restart the animation if it's already shaking
  main.classList.add("fx-shake");
  setTimeout(() => main.classList.remove("fx-shake"), 600);
}

function tumbleweed() {
  // A scribbled ball: a few overlapping loops.
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "-50 -50 100 100");
  for (let i = 0; i < 7; i++) {
    const loop = document.createElementNS(ns, "ellipse");
    loop.setAttribute("rx", String(44 - i * 3));
    loop.setAttribute("ry", String(30 + (i % 3) * 6));
    loop.setAttribute("transform", `rotate(${i * 26})`);
    svg.append(loop);
  }
  return svg;
}

function rain(emoji) {
  if (reduced) return;
  const drops = Array.from({ length: 24 }, () =>
    h("span", {
      class: "fx-rain",
      style: `left:${Math.random() * 96}vw;animation-delay:${Math.random() * 700}ms;font-size:${6 + Math.random() * 6}vh`,
    }, emoji));
  layer.firstChild?.append(...drops);
}

function confetti(count, ms = 2200) {
  if (reduced) return;
  const canvas = h("canvas", { class: "fx-confetti" });
  const scale = devicePixelRatio || 1;
  canvas.width = innerWidth * scale;
  canvas.height = innerHeight * scale;
  layer.firstChild?.append(canvas);
  const ctx = canvas.getContext("2d");
  const styles = getComputedStyle(document.documentElement);
  const colors = ["--gold", "--sky", "--coral", "--mint", "--text"].map((v) => styles.getPropertyValue(v).trim());
  const bits = Array.from({ length: count }, () => ({
    x: canvas.width * (0.3 + Math.random() * 0.4),
    y: canvas.height * 0.55,
    vx: (Math.random() - 0.5) * 34 * scale,
    vy: -(14 + Math.random() * 26) * scale,
    spin: Math.random() * Math.PI,
    turn: (Math.random() - 0.5) * 0.4,
    size: (8 + Math.random() * 10) * scale,
    color: pick(colors),
  }));
  const start = performance.now();
  const frame = (now) => {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    for (const b of bits) {
      b.vy += 0.9 * scale;
      b.vx *= 0.985;
      b.x += b.vx;
      b.y += b.vy;
      b.spin += b.turn;
      ctx.save();
      ctx.translate(b.x, b.y);
      ctx.rotate(b.spin);
      ctx.fillStyle = b.color;
      ctx.fillRect(-b.size / 2, -b.size / 4, b.size, b.size / 2);
      ctx.restore();
    }
    if (now - start < ms && canvas.isConnected) requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}
