// The addresses people can type, for the TV to show (/api/info): join_url, judge_url...
//
// The codes to scan can change while they're on the screen: to one that works over the internet,
// and back to the home Wi-Fi (gamemaster/tunnel.py). The server says so with "addresses".

const AGAIN_MS = 5000;   // the short one (gamemaster.local) is ready a few seconds after the first page opens

/** @type {(() => void)[]} */
const asking = [];

/** Calls show with the addresses now, again once the short one has had time to start, and whenever they change.
 * @param {(info: Record<string, any>) => void} show */
export function addresses(show) {
  const ask = () => fetch("/api/info", { cache: "no-store" }).then((r) => r.json()).then(show).catch(() => {});   // the code to scan still works
  asking.push(ask);
  ask();
  setTimeout(ask, AGAIN_MS);
}

/** The server said "addresses". */
export const addressesChanged = () => asking.forEach((ask) => ask());

/** The picture of a code. info: the last addresses. */
export const codeFor = (to, info) => `/qr.svg?to=${to}&codes=${info?.codes ?? 0}`;
