// What the TV is showing: the night as the server last sent it, and how far the show has got.

import { post } from "/static/shared/post.js";

export const tv = {
  /** @type {import("/static/shared/types").Night} */
  night: null,
  // While something is revealed (tv_show.js), how far it has got; what's in it depends on the phase:
  //   up       how many captains or finalists are up; for an award, whether its winner is
  //   landed   the round's games: 0 no card yet, 1 it's spinning, 2 it's up
  //   filled   how many places on each card have a name; now: the one being drawn, "card-place"
  //   judged   how many cards have their judges
  //   award    which one is being handed out
  /** @type {{ up?: any, landed?: number[], filled?: number[], judged?: number, now?: string, award?: number }} */
  show: null,
  /** @type {{ match: number, player: number | null } | null} */
  respin: null,            // one place on one card being drawn again
  just: "",                // what landed a moment ago, so only that bumps
  /** @type {Record<string, any> | null} */
  info: null,              // the addresses, for the code to scan and the line under it
};

export const name = (player) => tv.night.players[player].name;
export const team = (player) => tv.night.players[player].team;
export const list = (players) => players.map(name).join(", ").replace(/, ([^,]*)$/, " and $1");

/** One half of the round's matches: 0 or 1. A small crowd plays all at once, in the first. */
export const half = (number) => tv.night.matches.filter((m) => m.wave === number);
export const twoHalves = () => half(1).length > 0;

/** A panel's votes so far, or "" before the first. Never for whom. */
export const allVoted = (m) => m.panel && m.winner === null && m.voted.length === m.judges.length;
export const votesIn = (m) => (!m.panel || m.winner !== null || !m.voted.length ? ""
  : allVoted(m) ? "All votes are in" : `${m.voted.length} of ${m.judges.length} votes in`);

/** The order the places on a card fill in: one from each side, then their partners. Each is [side, place]. */
export const places = (match) => match.sides[0].flatMap((_, k) => match.sides.map((_, s) => [s, k]));

/** Say something to the server, on the step this screen is at. */
export const act = (action, args = {}) =>
  post("/api/night", { action, at: tv.night.at, ...args }).catch(() => {});   // no server: the next state sorts it out
