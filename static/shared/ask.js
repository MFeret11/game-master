// A small on-screen question with buttons, in place of the browser's confirm(),
// which a game controller can't answer. Works with a mouse, the keyboard
// (Esc cancels) and the judge's controller (gamepad.js).
//
//   const yes = await ask("Throw away this board?", [
//     { label: "Keep it", value: false }, { label: "Throw it away", value: true, kind: "bad" }]);
//
// Cancelling (Esc, the controller's B) gives the first choice's value.

import { h } from "/static/shared/live.js";

let current = null;   // { el, resolve, cancelValue }

export function ask(question, choices) {
  closeDialog();
  return new Promise((resolve) => {
    const buttons = choices.map((c, i) =>
      h("button", {
        class: `btn ${c.kind || (i === 0 ? "ghost" : "")}`,
        onclick: () => finish(c.value),
        "data-pad-default": i === 0 ? true : null,   // the safe choice starts selected
      }, c.label));
    const el = h("div", { class: "ask", role: "dialog", "aria-label": question },
      h("div", { class: "ask-box" },
        h("p", { class: "ask-question" }, question),
        h("div", { class: "ask-buttons" }, ...buttons)));
    document.body.append(el);
    current = { el, resolve, cancelValue: choices[0]?.value };
    buttons[0]?.focus();
  });
}

function finish(value) {
  if (!current) return;
  const { el, resolve } = current;
  current = null;
  el.remove();
  resolve(value);
}

export const dialogOpen = () => current !== null;

export function closeDialog() {
  if (current) finish(current.cancelValue);
}

document.addEventListener("keydown", (e) => {
  if (current && e.key === "Escape") {
    e.preventDefault();
    e.stopImmediatePropagation();
    closeDialog();
  }
}, true);
