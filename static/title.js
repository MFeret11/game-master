// The title screen, like a console game's: "GAME MASTER / PERIL!" over a
// spinning sunburst, with embers drifting up and a drum roll into a big chord.
// Shown when the TV page opens and after "Play again". Any controller button
// (gamepad.js), key or click moves on.
//
// The pictures are drawn by tools/make_art.py (static/title/); the sunburst,
// embers, flash and shine are plain CSS (styles.css, "Title screen").

import { h } from "/static/live.js";
import { sounds } from "/static/sounds.js";

const EMBERS = 28;             // glowing specks rising behind the title

let el = null;

// big: the game's name under GAME MASTER (a picture from tools/make_art.py),
// with an optional tagline under it.
const PERIL = { src: "/static/title/peril.png", alt: "Peril!", tagline: "Definitely not a famous quiz show" };

export function showTitle(big = PERIL) {
  if (el) return;
  const embers = Array.from({ length: EMBERS }, () => h("i", {
    style: `left:${Math.random() * 100}%;animation-delay:${-Math.random() * 7}s;` +
      `animation-duration:${5 + Math.random() * 4}s;--size:${0.4 + Math.random() * 0.7}vh`,
  }));
  el = h("div", { class: "title-screen", id: "title-screen" },
    h("div", { class: "title-rays" }),
    h("div", { class: "title-embers" }, ...embers),
    h("div", { class: "title-words" },
      h("img", { class: "title-small", src: "/static/title/game-master.png", alt: "Game Master" }),
      h("div", { class: "title-big" },
        h("img", { src: big.src, alt: big.alt }),
        h("div", { class: "title-shine" })),
      big.tagline ? h("div", { class: "title-tagline" }, big.tagline) : null),
    h("div", { class: "title-flash" }),
    h("div", { class: "title-press" }, "Press any button"));
  document.body.append(el);
  sounds.title();
  addEventListener("keydown", dismissTitle, { once: true, capture: true });
  addEventListener("pointerdown", dismissTitle, { once: true, capture: true });
}

export const titleShowing = () => el !== null;

export function dismissTitle(e) {
  if (!el) return;
  e?.preventDefault?.();
  e?.stopImmediatePropagation?.();
  sounds.press();
  el.classList.add("leaving");
  const gone = el;
  el = null;
  setTimeout(() => gone.remove(), 400);
}
