// Left alone for a while (a party can leave it up for hours), the room dims and
// the machine drifts a few pixels now and then, so nothing bright sits on the
// same spot of the TV. Any button wakes it, and that press does nothing else.
// ?idle=<seconds> sets a shorter wait, for trying it out.

const IDLE_MS = (Number(new URLSearchParams(location.search).get("idle")) || 10 * 60) * 1000;
const CHECK_MS = 5000;         // how often to see whether it's been left alone long enough
const DRIFT_MS = 60 * 1000;    // how often the resting machine moves
const DRIFT_PX = 14;           // how far it may move: either way across, but only down,
                               // since the cabinet runs off the bottom of the TV
let lastInput = Date.now();
let drifting = null;           // while resting: the timer that moves the machine

function rest() {
  document.body.classList.add("resting");
  const move = () => {
    const px = (from, to) => `${Math.round(from + Math.random() * (to - from))}px`;
    document.body.style.setProperty("--drift-x", px(-DRIFT_PX, DRIFT_PX));
    document.body.style.setProperty("--drift-y", px(0, DRIFT_PX));
  };
  move();
  drifting = setInterval(move, DRIFT_MS);
}

// Someone's here: true if it was resting, and this only woke it.
export function wake() {
  lastInput = Date.now();
  if (!drifting) return false;
  clearInterval(drifting);
  drifting = null;
  document.body.classList.remove("resting");
  document.body.style.removeProperty("--drift-x");
  document.body.style.removeProperty("--drift-y");
  return true;
}

// Rest whenever it's left alone, unless busy() says something is going on.
export function restWhenIdle(busy) {
  setInterval(() => {
    if (busy()) lastInput = Date.now();
    else if (!drifting && Date.now() - lastInput >= IDLE_MS) rest();
  }, CHECK_MS);
}
