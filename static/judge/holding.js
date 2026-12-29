// Press and hold: for the judge's buttons that show the room an answer. Once they've seen it,
// Undo can't help, so a brush of the thumb must not do it. Everything else takes one tap.
//
// The page draws its buttons anew whenever something changes, maybe under the finger. So the
// hold is remembered here by the button's id (data-hold), not by its element.

const HOLD_MS = 500;
const SLIDE_OFF = 30;      // px: a finger that moves this far has changed its mind

// Said on both games' rules screens, before the first answer.
export const HOLD_TIP = "Judge: buttons take one tap, and Undo takes it back. The ones that show the room an answer need a press and hold.";

/** @type {{ id: string, x: number, y: number, at: number, timer: number } | null} */
let held = null;
let tooShort = () => {};

/** What a button needs to be held. ready: can it be pressed now?  run: what it does. */
export const hold = (id, ready, run) => ({
  "data-hold": id,
  onpointerdown: (e) => {
    if (!ready() || e.button > 0) return;
    letGo();
    held = { id, x: e.clientX, y: e.clientY, at: performance.now(), timer: setTimeout(() => { letGo(); run(); }, HOLD_MS) };
    showHeld();
  },
  onclick: (e) => { if (e.detail === 0 && ready()) run(); },   // a keyboard or a screen reader: it can't be a slip of the thumb
  oncontextmenu: (e) => e.preventDefault(),                    // a long press opens a menu on some phones
});

/** Stop the hold, if there is one: the finger is up, or the game has moved on. */
export function letGo() {
  if (!held) return;
  clearTimeout(held.timer);
  held = null;
  showHeld();
}

/** Fill the button that's being held. Call it after drawing, too. */
export function showHeld() {
  for (const el of /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll("[data-hold]"))) {
    const on = el.dataset.hold === held?.id;
    if (on) el.style.setProperty("--held", `${Math.round(held.at - performance.now())}ms`);   // picks up where it was
    el.classList.toggle("held", on);
  }
}

/** say: what to do when someone taps instead of holding. */
export function onTooShort(say) { tooShort = say; }

addEventListener("pointerup", () => {
  if (!held) return;
  letGo();
  tooShort();
});
addEventListener("pointercancel", letGo);    // the finger is scrolling
addEventListener("pointermove", (e) => {
  if (held && Math.hypot(e.clientX - held.x, e.clientY - held.y) > SLIDE_OFF) letGo();
});
