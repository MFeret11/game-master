// The addresses people can type, for the TV to show (/api/info): join_url, judge_url...

const AGAIN_MS = 5000;   // the short one (gamemaster.local) is ready a few seconds after the first page opens

/** Calls show with the addresses now, and again once the short one has had time to start.
 * @param {(info: Record<string, any>) => void} show */
export function addresses(show) {
  const ask = () => fetch("/api/info", { cache: "no-store" }).then((r) => r.json()).then(show).catch(() => {});   // the code to scan still works
  ask();
  setTimeout(ask, AGAIN_MS);
}
