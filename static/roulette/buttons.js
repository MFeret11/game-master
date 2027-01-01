// The buttons: any controller drives the cabinet (no roles, unlike Peril), and so does a keyboard.
// Keyboard: arrows, Enter = A, Escape/Backspace = B, X, Y, S = Start, Tab = Select (hold it).

import { isHeld, readControllers } from "/static/shared/controllers.js";

const KEYS = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down",
  Enter: "a", " ": "a", Escape: "b", Backspace: "b", Tab: "select", x: "x", y: "y", s: "start" };

let keyA = false;         // Enter or Space held down

/** A held down on any controller, or the keyboard. */
export const aHeld = () => keyA || isHeld("a");

// press(button, source), selectUp(source): who pressed it matters only for holding Select.
export function listen(press, selectUp) {
  readControllers({
    press: (id, button) => press(button, id),
    released: (id, button) => { if (button === "select") selectUp(id); },
    gone: selectUp,
  });
  document.addEventListener("keydown", (e) => {
    const button = KEYS[e.key];
    if (!button) return;
    e.preventDefault();
    if (button === "a") keyA = true;
    if (!e.repeat) press(button, "keys");
  });
  document.addEventListener("keyup", (e) => {
    if (KEYS[e.key] === "select") selectUp("keys");
    if (KEYS[e.key] === "a") keyA = false;
  });
}
