// How loud the party's playlist (Spotify, on the console) should be right now. The server
// does the fading (music.py), and only listens to the console's own screen.

export const MUSIC = {
  full: 100,
  low: 30,      // while the TV is drawing
  game: 20,     // under Household Quarrel or Peril
  under: 8,     // under the "come sit down" song
};

let level = null;

export function setMusic(live, to) {
  if (to === level) return;
  if (live.send({ type: "music", level: to })) level = to;
}

// A new connection may be to a server that has just started: say it again.
export function musicAgain(live) {
  const to = level;
  level = null;
  if (to !== null) setMusic(live, to);
}
