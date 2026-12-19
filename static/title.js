// The title screen, like a console game's: the GAMEMASTER sign over the game's
// own logo and backdrop, with a drum roll into a big chord.
// Shown when the TV page opens and after "Play again". Any controller button
// (gamepad.js), key or click moves on.
//
// The pictures are drawn by tools/make_art.py (static/title/); the flash and
// shine are plain CSS (styles.css, "Title screen").

import { h } from "/static/live.js";
import { sounds } from "/static/sounds.js";

let el = null;

// Each game's title: its logo under GAME MASTER, its backdrop, and a tagline.
// name picks the game's look in styles.css (.title-screen.peril / .quarrel).
export const TITLES = {
  peril: { name: "peril", src: "/static/title/peril.png", bg: "/static/title/peril-bg.jpg",
           alt: "Peril!", tagline: "The famous quiz game" },
  quarrel: { name: "quarrel", src: "/static/title/quarrel.png", bg: "/static/title/quarrel-bg.jpg",
             alt: "Household Quarrel!", tagline: "The famous survey game" },
};

export function showTitle(big = TITLES.peril) {
  if (el) return;
  el = h("div", {
    class: `title-screen ${big.name}`, id: "title-screen",
    style: `--title-bg:url(${big.bg});--title-logo:url(${big.src})`,
  },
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
