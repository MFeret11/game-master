// A controller answering a question on the screen (ask.js): up and down, A picks, B or Start backs out.

import { closeDialog } from "/static/shared/ask.js";
import { sounds } from "/static/shared/sounds.js";

export function dialogPress(button) {
  const buttons = [.../** @type {NodeListOf<HTMLButtonElement>} */ (document.querySelectorAll(".ask button"))];
  const at = buttons.findIndex((b) => b === document.activeElement);
  if (button === "b" || button === "start") return (sounds.back(), closeDialog());
  if (button === "a") return (sounds.press(), (buttons[at] || buttons[0]).click());
  const step = { up: -1, left: -1, down: 1, right: 1 }[button];
  if (step) {
    sounds.move();
    buttons[Math.min(buttons.length - 1, Math.max(0, at + step))].focus();
  }
}
