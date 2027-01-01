// The cabinet's rules: which games go on which reel, and where a reel may stop. No drawing here.
//
// Games already played are crossed off in every format, and the reel never stops on them until
// Start fresh (players can still pick one by hand). The category reel never stops on a category
// with nothing left to play, or on the last game's category twice in a row (the server keeps
// track: gamemaster/roulette/played.py).

export const FORMATS = [
  { id: "1v1", name: "1 v 1", note: "Head to head", pads: 2 },   // pads: controllers it needs
  { id: "2v2", name: "2 v 2", note: "Two teams of two", pads: 4 },
  { id: "ffa", name: "Free-for-all", note: "Four players, no teams", pads: 4 },
];

// Small categories share a row in the four-player formats, so each category on
// the reel has a fair number of games. Names are the challenges folder names.
const MERGES = {
  "2v2": [{ name: "Racing & Shooters", of: ["Racing", "Shooters"] },
          { name: "Minigames & Puzzle", of: ["Minigames", "Puzzle"] }],
  ffa: [{ name: "Racing & Shooters", of: ["Racing", "Shooters"] },
        { name: "Minigames & Puzzle", of: ["Minigames", "Puzzle"] }],
};

export const formatOf = (id) => FORMATS.find((f) => f.id === id);

/** Whether any game is marked familiar: without one there's no setting to switch. */
export const anyFamiliar = (categories) => categories.some((c) => c.games.some((g) => g.familiar));

// The categories and games that suit a format, and with familiarOnly only the games most people
// know (all of them, if none of those suit it). Every game keeps its place in the
// full list (the server's indexes for playing it): its category as `cat`, itself
// as `index`. A series keeps only the games that suit, each with its own `index`.
// Categories in MERGES for the format become one, at the first one's place.
export function suiting(categories, format, familiarOnly = false) {
  const fits = (g) => (!g.formats || g.formats.includes(format)) && (!familiarOnly || g.familiar);
  const cats = categories.map((c, ci) => ({
    name: c.name, members: [c.name],
    games: c.games.map((g, gi) => ({
      ...g, cat: ci, index: gi,
      versions: (g.versions || []).map((v, vi) => ({ ...v, index: vi })).filter(fits),
    })).filter((g, gi) => (c.games[gi].versions?.length ? g.versions.length : fits(g))),
  })).filter((c) => c.games.length);
  if (familiarOnly && !cats.length) return suiting(categories, format);
  for (const m of MERGES[format] || []) {
    const parts = cats.filter((c) => m.of.includes(c.name));
    if (parts.length < 2) continue;
    const merged = { name: m.name, members: parts.map((c) => c.name), games: parts.flatMap((c) => c.games) };
    cats.splice(cats.indexOf(parts[0]), 1, merged);
    for (const c of parts.slice(1)) cats.splice(cats.indexOf(c), 1);
  }
  return cats;
}

// A reel. The bar starts on the first row it could stop on.
function newReel(kind, rows, pos = Math.max(0, rows.findIndex((r) => !r.out))) {
  return { kind, rows, pos, pulled: false, landed: [] };
}

export const formatReel = (lastFormat) => newReel("format", FORMATS.map((f) => ({ name: f.name, format: f.id })),
  Math.max(0, FORMATS.findIndex((f) => f.id === lastFormat)));

// Every category is as likely as the next, however many games it has. The last game's category,
// and any with every game played, show but the reel never stops on them. If that leaves none, the
// last one again; if every game that suits the format has been played, they all count again.
export function categoryReel(categories, lastCategory) {
  const all = categories.map((c) => ({ name: c.name, category: c, done: c.games.every((g) => g.played) }));
  const justPlayed = (row) => row.category.members.includes(lastCategory);
  const left = all.filter((row) => !row.done);
  let can = left.length ? left : all;
  if (can.some((row) => !justPlayed(row))) can = can.filter((row) => !justPlayed(row));
  return newReel("category", all.map((row) => ({ ...row, done: row.done && left.length > 0, out: !can.includes(row) })));
}

// A category's games; played ones are crossed off. A category with all of them played can
// still be picked by hand, and then they all count again.
export function gameReel(category) {
  const fresh = category.games.some((g) => !g.played);
  return newReel("game", category.games.map((g) => ({ ...g, out: fresh && !!g.played })));
}

// Where a pull stops. Pulling again on the games reel never stops on a game it already stopped
// on this round, while there is another to stop on.
export function drawRow(reel) {
  let can = reel.rows.flatMap((row, i) => (row.out ? [] : [i]));
  const unseen = can.filter((i) => !reel.landed.includes(i));
  if (reel.kind === "game" && unseen.length) can = unseen;
  return can[Math.floor(Math.random() * can.length)];
}
