// Sending a tap to the server, and showing that it was taken.
//
// On good Wi-Fi the answer is there before anyone notices. On a crowded party's it can take a
// moment, and a button that does nothing looks broken: so the button that was tapped pulses
// until the answer is in (base.css, button.sent).

const GIVE_UP_MS = 10000;        // no answer by then: the Wi-Fi is gone, and the page should say so

/** @type {Element | null} */
let tapped = null;               // the button of the last tap
document.addEventListener("click", (e) => {
  tapped = e.target instanceof Element ? e.target.closest("button") : null;
}, true);
// An iPhone only shows a button pressed (:active) on a page that listens for touches.
document.addEventListener("touchstart", () => {}, { passive: true });

/**
 * Send body as JSON. Throws if there's no answer.
 * patient: wait however long it takes. A new game may have to download the quiz-show clues first.
 */
export async function post(path, body = {}, { patient = false } = {}) {
  const button = tapped, stop = new AbortController();
  tapped = null;
  button?.classList.add("sent");
  const giveUp = patient ? 0 : setTimeout(() => stop.abort(), GIVE_UP_MS);
  try {
    return await fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: stop.signal,
    });
  } finally {
    clearTimeout(giveUp);
    button?.classList.remove("sent");
  }
}
