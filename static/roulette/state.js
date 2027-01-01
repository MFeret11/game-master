// What the cabinet is doing right now, in one place: every other file here reads and changes it.

export const machine = {
  /** @type {any[]} */
  categories: [],          // everything the server has: [{ name, image, games: [{ name, played, versions: [...] }] }]
  familiarOnly: false,     // the setting: only games marked familiar are in the machine (Start switches it)
  canPlay: false,          // only on the console itself
  lastCategory: null,      // the category of the last game played: its reel skips it once

  format: null,            // the FORMATS id the first reel stopped on (rules.js)
  // The reels, as far as they are filled: format, category, game. Each is { kind, rows, pos, pulled, landed }:
  //   rows    its names, in order: [{ name, out }] and more (out: it can't stop there)
  //   pos     the row in the bar; fractional while the reel moves. It counts on past the end of
  //           the list (inBar() wraps it).
  //   pulled  the arm was pulled on this reel: pulling again uses a respin
  //   landed  the rows it has stopped on
  /** @type {any[]} */
  reels: [],
  active: 0,               // the reel up/down, A and X work on
  respins: { format: 0, category: 0, game: 0 },   // pulls again left on each reel

  /** @type {number | null} */
  winner: null,            // the row the games reel stopped on, or that was picked: its card is up
  version: 0,              // the highlighted game, if the winner is a series
  winSpun: false,          // it came from a pull (Jackpot), not a pick

  // While one of these is on, buttons do nothing.
  spinning: false,
  celebrating: false,      // the winner's moment: lights on the machine, the card not up yet
  shuffling: false,        // picking one of a series at random
  starting: false,         // a game is on its way
};

export const activeReel = () => machine.reels[machine.active];

/** The row in the bar of the reel in use. */
export function inBar() {
  const { pos, rows } = activeReel();
  return ((Math.round(pos) % rows.length) + rows.length) % rows.length;
}

export const won = () => machine.reels[2].rows[machine.winner];

/** The winner's games, if it's a series. */
export const versions = () => (machine.winner === null ? [] : won().versions || []);

/** The game that will be played: the winner, or the highlighted game of a series. */
export const chosen = () => (versions().length ? versions()[machine.version] : won());
