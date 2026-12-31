// Who's ahead, and who plays off for the trophy. Only from what someone tapped in (tonight.points on the server).

// Two from each team, so one that runs away with the season doesn't fill the playoffs by itself: by points
// alone, it had all four spots in about three of four simulated evenings.
const SPOTS_EACH = 2;
const NAMED_AT_MOST = 4;         // more people tied than this are counted, not named
export const IN_SHORT = "The top two from each team play off for the trophy.";

/** @typedef {import("/static/shared/types").Shelf} Shelf */
/** @typedef {import("/static/shared/types").ShelfPlayer} Player */

/** Did anyone write anything down? @param {Shelf} shelf */
export const keepingPoints = (shelf) => Object.values(shelf.points).some(Boolean);

/** Everyone, the most points first. @param {Shelf} shelf @param {Player[]} players */
export const standings = (shelf, players = shelf.players) => [...players].sort((a, b) => shelf.points[b.id] - shelf.points[a.id]);

/** A team's best two, or who still has to play for a spot because they're tied.
    @param {Shelf} shelf  @param {"red" | "blue"} color
    @returns {{ sure: Player[], tied: Player[], spots: number }} spots: how many of the tied get in */
function best(shelf, color) {
  const all = standings(shelf, shelf.players.filter((p) => p.team === color)), points = (/** @type {Player} */ p) => shelf.points[p.id];
  if (all.length <= SPOTS_EACH) return { sure: all, tied: [], spots: 0 };
  const last = points(all[SPOTS_EACH - 1]);
  if (points(all[SPOTS_EACH]) < last) return { sure: all.slice(0, SPOTS_EACH), tied: [], spots: 0 };
  const sure = all.filter((p) => points(p) > last);
  return { sure, tied: all.filter((p) => points(p) === last), spots: SPOTS_EACH - sure.length };
}

const named = (/** @type {Player[]} */ players) => players.map((p) => p.name).join(", ");

function stillTied(/** @type {string} */ team, { sure, tied, spots }) {
  if (!tied.length) return `${team}: ${named(sure)}.`;
  const who = tied.length > NAMED_AT_MOST ? `${tied.length} people` : named(tied);
  return `${team}: ${sure.length ? `${named(sure)}, and ` : ""}${who} tied for ${spots > 1 ? `${spots} spots` : "one spot"}.`;
}

/** The playoffs in a sentence or two: who plays whom, or who has to settle a tie first. @param {Shelf} shelf */
export function playoffs(shelf) {
  const red = best(shelf, "red"), blue = best(shelf, "blue");
  if (red.tied.length || blue.tied.length) return `${stillTied("Red", red)} ${stillTied("Blue", blue)} A quick game settles a tie.`;
  if (red.sure.length < SPOTS_EACH || blue.sure.length < SPOTS_EACH) return IN_SHORT;
  return `Semifinals: ${red.sure[0].name} vs. ${blue.sure[1].name}, ${blue.sure[0].name} vs. ${red.sure[1].name}. The winners play for the trophy.`;
}
