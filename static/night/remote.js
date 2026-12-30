// The tablet by the TV: everything there is to tap (SPEC §4). Guests' phones have their own page (me.js).
//
// Three tabs: Now (now_tab.js, what the night needs next), People (people_tab.js) and Games
// (games_tab.js). Every device that opens it shows the same. tablet.js has
// what the tabs share; this file draws the page and keeps it up to date.

import { Live, h } from "/static/shared/live.js";
import { keepAwake } from "/static/shared/awake.js";
import { gamesTab } from "/static/night/games_tab.js";
import { nowTab } from "/static/night/now_tab.js";
import { peopleTab } from "/static/night/people_tab.js";
import { MY_ID, alt, button, closeAll, head, newStep, onRedraw, tablet } from "/static/night/tablet.js";

const BACK_TO_NOW_MS = 60000;    // left alone, the tablet is ready for the next person
const TABS = { now: { label: "Now", panel: nowTab }, people: { label: "People", panel: peopleTab }, games: { label: "Games", panel: gamesTab } };

const app = document.getElementById("app");

function draw() {
  if (!tablet.night) return app.replaceChildren(...head("Game Master", "Open the night on the TV, and this fills in by itself."));
  const typed = whatsTyped();
  const tabs = Object.entries(TABS).map(([key, { label }]) =>
    button(label, () => { tablet.tab = /** @type {any} */ (key); tablet.ballots = null; draw(); scrollTo(0, 0); }, { "aria-pressed": String(tablet.tab === key) }));
  app.replaceChildren(h("nav", { class: "rm-tabs" }, ...tabs), ...TABS[tablet.tab].panel().filter(Boolean),
    ...(localStorage.getItem(MY_ID) ? [alt("Back to my own page", () => { location.href = "/me"; })] : []));     // the host's phone
  typed.putBack();
}

// Drawing makes new text boxes: what's being typed stays, and so does the cursor.
function whatsTyped() {
  const boxes = () => /** @type {HTMLInputElement[]} */ ([...app.querySelectorAll("input[id]")]);
  const before = new Map(boxes().map((box) => [box.id, box.value]));
  const cursor = /** @type {HTMLInputElement} */ (document.activeElement);
  const typing = cursor?.id, at = cursor?.selectionStart;
  return {
    putBack() {
      for (const box of boxes()) {
        const isTeam = box.id.startsWith("team");      // a team's name: the server's, unless it's being changed here
        if (!before.has(box.id) || (isTeam && box.id !== typing)) continue;
        box.value = before.get(box.id);
        if (box.id !== typing) continue;
        box.focus();
        try { box.setSelectionRange(at, at); } catch { /* not a text field */ }
      }
    },
  };
}

// The answer, or the word to act out, for the match in the spotlight: asked for separately,
// because every screen gets the rest.
let secretFor = "";
async function loadSecret() {
  const { at, spot } = tablet.night, now = spot?.has_secret ? `${at}:${spot.match}:${spot.n}` : "";
  if (now === secretFor) return;
  secretFor = now;
  tablet.secret = null;
  if (!now) return;
  try {
    const { secret } = await (await fetch("/api/night/secret", { cache: "no-store" })).json();
    if (secretFor !== now) return;                 // it has changed since
    tablet.secret = secret;
    draw();
  } catch { secretFor = ""; }                      // the next update asks again
}

let touched = Date.now();
for (const kind of ["pointerdown", "keydown"]) addEventListener(kind, () => { touched = Date.now(); });
setInterval(() => {
  const { tab, voter, missing, choosing } = tablet;
  if (Date.now() - touched < BACK_TO_NOW_MS || (tab === "now" && !voter && missing === null && !choosing)) return;
  tablet.tab = "now";
  closeAll();
  draw();
}, 5000);

const live = new Live({
  onMessage: (msg) => {
    if (msg.type !== "state") return;
    const before = tablet.night, now = msg.state.night;
    tablet.night = now;
    if (before && now && (before.at !== now.at || before.id !== now.id)) {
      newStep();
      closeAll();
      if (tablet.tab === "now") scrollTo(0, 0);
    }
    if (now) loadSecret();
    draw();
  },
  onStatus: (status) => document.getElementById("banner").classList.toggle("show", status === "offline"),
});
onRedraw(draw);
live.start();
keepAwake();
draw();
