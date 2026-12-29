// What the TV is showing: the night as the server last sent it, and how far the show has got.

export const tv = {
  /** @type {import("/static/shared/types").Night} */
  night: null,
  // While something is revealed (tv_show.js), how far it has got; what's in it depends on the phase:
  //   up       how many captains or finalists are up; for an award, whether its winner is
  //   landed   the wave's games: 0 no card yet, 1 it's spinning, 2 it's up
  //   filled   how many places on each card have a name; now: the one being drawn, "card-place"
  //   award    which one is being handed out
  /** @type {{ up?: any, landed?: number[], filled?: number[], now?: string, award?: number }} */
  show: null,
  /** @type {{ match: number, player: number | null } | null} */
  respin: null,            // one place on one card being drawn again
  just: "",                // what landed a moment ago, so only that bumps
  joinUrl: "",             // the address under the code to scan
};

export const name = (player) => tv.night.players[player].name;
export const team = (player) => tv.night.players[player].team;
export const list = (players) => players.map(name).join(", ").replace(/, ([^,]*)$/, " and $1");

/** The wave's players still to come, if there's a second one. */
export const secondWave = () => tv.night.crews[1] || [];

/** The order the places on a card fill in: one from each side, then their partners. Each is [side, place]. */
export const places = (match) => match.sides[0].flatMap((_, k) => match.sides.map((_, s) => [s, k]));

/** Say something to the server, on the step this screen is at. */
export const act = (action, args = {}) => fetch("/api/night", {
  method: "POST", headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ action, at: tv.night.at, ...args }),
}).catch(() => {});   // no server: the next state sorts it out
