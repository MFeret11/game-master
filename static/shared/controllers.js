// Reading game controllers, for every page they work on. This file knows which ones are on and
// what's pressed; the page decides what it means.
//
// They come from two places: the browser, and on a console the server (gamepads.py) over the
// WebSocket, because the console's browser can't see them. Once the server sends any list it's
// the only source: the browser may see the same controller too, and a press must never count twice.

// Standard mapping (https://w3c.github.io/gamepad/#remapping), as Xbox pads report it.
const BUTTONS = { 0: "a", 1: "b", 2: "x", 3: "y", 8: "select", 9: "start", 12: "up", 13: "down", 14: "left", 15: "right" };
const DIRECTIONS = ["up", "down", "left", "right"];
const STICK_DEAD_ZONE = 0.6;
const REPEAT_FIRST_MS = 380;   // hold a direction: first repeat after this long
const REPEAT_MS = 130;         // then this often

let page = null;               // what the page passed to readControllers
let serverPads = null;         // [{ id, pressed: [button numbers] }] from the server, on a console
const on = new Map();          // controller id -> { held: Set of button names, repeatAt }

/**
 * press(id, button)    a button went down, or a direction is still held
 * connected(id)        a controller turned up (optional)
 * gone(id)             it fell asleep, or was switched off (optional)
 * released(id, button) a button was let go (optional)
 * @param {{ press: (id: string, button: string) => void, connected?: (id: string) => void,
 *           gone?: (id: string) => void, released?: (id: string, button: string) => void }} handlers
 */
export function readControllers(handlers) {
  page = handlers;
  const poll = (now) => {
    read(now);
    requestAnimationFrame(poll);
  };
  requestAnimationFrame(poll);
}

/** The server's list of controllers and what's held on each (a "pads" message). */
export function setServerPads(list) {
  serverPads = list;
  // Act on each message as it arrives: a quick tap's press and release can
  // both land between two animation frames, and polling alone would miss it.
  if (page) read(performance.now());
}

export const isHeld = (button) => [...on.values()].some((pad) => pad.held.has(button));
export const controllerCount = () => on.size;

function read(now) {
  const list = serverPads ? serverPads.map((p) => ({ id: `server:${p.id}`, held: names(p.pressed) })) : fromBrowser();
  for (const id of [...on.keys()]) {
    if (list.some((pad) => pad.id === id)) continue;
    on.delete(id);                     // it can't let go of its buttons any more: they're forgotten
    page.gone?.(id);
  }
  for (const { id, held } of list) {
    if (!on.has(id)) {
      on.set(id, { held: new Set(), repeatAt: 0 });
      page.connected?.(id);
    }
    update(id, held, now);
  }
}

const names = (numbers) => new Set(numbers.flatMap((n) => BUTTONS[n] || []));

function fromBrowser() {
  return [...(navigator.getGamepads?.() || [])].filter(Boolean).map((gp) => {
    const held = names(gp.buttons.flatMap((b, i) => (b.pressed ? [i] : [])));
    const [x = 0, y = 0] = gp.axes;
    if (y < -STICK_DEAD_ZONE) held.add("up");
    if (y > STICK_DEAD_ZONE) held.add("down");
    if (x < -STICK_DEAD_ZONE) held.add("left");
    if (x > STICK_DEAD_ZONE) held.add("right");
    return { id: `browser:${gp.index}`, held };
  });
}

// One controller's buttons now: new presses act at once, held directions repeat.
function update(id, held, now) {
  const pad = on.get(id), before = pad.held;
  pad.held = held;
  for (const button of held) {
    if (!before.has(button)) pad.repeatAt = now + REPEAT_FIRST_MS;
    else if (DIRECTIONS.includes(button) && now >= pad.repeatAt) pad.repeatAt = now + REPEAT_MS;
    else continue;
    page.press(id, button);
  }
  for (const button of before) if (!held.has(button)) page.released?.(id, button);
}
