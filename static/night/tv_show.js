// The show: in seven phases the server has already drawn something, and the TV reveals it bit by
// bit. When it's done it says so ("drawn"), and the night moves on. If someone taps Skip, or the
// page is reloaded, nothing is lost: the result was decided before the show began.
//
// Words tumble through the place on the page marked data-tumble, then the result lands there.
// Anything newer stops a show that is still going (stopShow).

import { jingle, sounds } from "/static/shared/sounds.js";
import { act, name, places, tv } from "/static/night/tv_state.js";

// How long some draws may take, however many people there are.
const DEAL_MS = 9000, GAMES_MS = 6000, NAMES_MS = 7000, JUDGES_MS = 2000;
const LAST_NAMES = 3, LAST_NAME_MS = 1200;   // the end of the names is slow: that's the suspense
const FINALISTS_MS = 12000;      // how long bringing up the finalists may take, however many
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

let run = 0;                     // which show is on: each keeps its number, and stops once there's a newer one
let draw = () => {};
export const onDraw = (redraw) => { draw = redraw; };

export const isShow = (phase) => phase in SHOWS;

export function stopShow() {
  run++;
  tv.show = tv.respin = null;
}

/** Reveal what this phase has drawn. */
export async function startShow() {
  const mine = ++run;
  tv.respin = null;
  await SHOWS[tv.night.phase](mine);
  if (mine === run) act("drawn");
}

/** A veto, a re-roll or a stand-in: one place on one card is drawn again. */
export async function spinAgain() {
  const mine = ++run, { match, player } = tv.night.spin, isGame = player === null;
  tv.respin = { match, player };
  draw();
  if (isGame) sounds.lever();
  if (!await tumble(isGame ? gameNames() : playerNames(), isGame ? 2200 : 1800, mine)) return;
  tv.respin = null;
  const { sides } = tv.night.matches[match];
  const place = places(tv.night.matches[match]).findIndex(([s, k]) => sides[s][k] === player);
  land(isGame ? `g${match}` : `${match}-${place}`, true);
}

const playerNames = () => tv.night.players.map((p) => p.name);
const gameNames = () => tv.night.challenges.map((g) => g.name);

const wait = (ms) => new Promise((done) => setTimeout(done, calm ? Math.min(ms, 150) : ms));

// Words tumble through the marked place, slower and slower. False if something else took over.
async function tumble(words, ms, mine) {
  const from = performance.now(), length = calm ? 100 : ms;
  let last = null;
  while (performance.now() - from < length) {
    if (mine !== run) return false;
    const place = document.querySelector("[data-tumble]");
    if (place) {
      const others = words.length > 1 ? words.filter((word) => word !== last) : words;
      last = others[Math.floor(Math.random() * others.length)];
      place.textContent = last;
      place.classList.add("tumbling");
      sounds.clack();
    }
    const done = (performance.now() - from) / length;
    await wait(55 + 260 * done * done);
  }
  return mine === run;
}

// Sounds are for the big moments: a landing is a low clunk, and only the last of a draw gets the ding.
function land(key, last) {
  tv.just = key;
  sounds.reelStop();
  if (last) sounds.chosen(.05);
  draw();
}

const SHOWS = {
  async captains(mine) {
    const { captains, shown } = tv.night;
    tv.show = { up: shown };             // the ones tapped by hand are up already
    draw();
    await wait(400);
    if (mine !== run) return;            // skipped already
    while (tv.show.up < captains.length) {
      if (!await tumble(playerNames(), 2000, mine)) return;
      tv.show.up++;
      land(`c${tv.show.up - 1}`, tv.show.up === captains.length);
      await wait(800);
      if (mine !== run) return;
    }
    await wait(600);
  },

  // Teams at random: everyone lands on one, quicker and quicker.
  async dealing(mine) {
    const { dealt } = tv.night, each = Math.min(700, DEAL_MS / dealt.length);
    tv.show = { up: 0 };
    draw();
    sounds.rumble();
    await wait(600);
    while (mine === run && tv.show.up < dealt.length) {
      if (!await tumble(playerNames(), each, mine)) return;
      tv.show.up++;
      land(`p${dealt[tv.show.up - 1]}`, tv.show.up === dealt.length);
    }
    await wait(900);
  },

  async group(mine) {
    tv.show = {};
    draw();
    sounds.rumble();
    if (await tumble(tv.night.group_games.map((g) => g.name), 3800, mine)) jingle("start");
  },

  async games(mine) {
    const { matches } = tv.night, each = Math.min(1200, GAMES_MS / matches.length);
    tv.show = { landed: matches.map(() => 0), filled: matches.map(() => 0) };
    draw();
    for (const i of matches.keys()) {
      const last = i === matches.length - 1;
      tv.show.landed[i] = 1;
      draw();
      if (!await tumble(gameNames(), last ? 1600 : each * .7, mine)) return;
      tv.show.landed[i] = 2;
      land(`g${i}`, last);
      await wait(each * .3);
      if (mine !== run) return;
    }
  },

  // The first name lands on every card, then the opponents come round: for a while, everyone has
  // half a match. Then the judges, a card at a time.
  async names(mine) {
    const { matches } = tv.night;
    tv.show = { filled: matches.map(() => 0) };
    draw();
    sounds.rumble();
    await wait(400);
    const most = Math.max(...matches.map((m) => places(m).length));
    const turns = Array.from({ length: most }, (_, k) => matches.flatMap((m, i) => (k < places(m).length ? [[i, k]] : []))).flat();
    const each = Math.min(1000, NAMES_MS / turns.length), judged = matches.some((m) => m.judges.length);
    const left = new Set(matches.flatMap((m) => m.sides.flat()));
    for (const [turn, [i, k]] of turns.entries()) {
      if (mine !== run) return;
      const toGo = turns.length - turn;
      if (toGo <= LAST_NAMES) sounds.heartbeat();
      tv.show.now = `${i}-${k}`;
      draw();
      if (!await tumble([...left].map(name), toGo <= LAST_NAMES ? LAST_NAME_MS : each * .75, mine)) return;
      const [side, place] = places(matches[i])[k];
      left.delete(matches[i].sides[side][place]);
      tv.show.filled[i] = k + 1;
      tv.show.now = null;
      land(`${i}-${k}`, toGo === 1 && !judged);
      await wait(each * .25);
    }
    await wait(500);
    for (const i of judged ? matches.keys() : []) {
      if (mine !== run) return;
      tv.show.judged = i + 1;
      land(`j${i}`, i === matches.length - 1);
      await wait(Math.min(600, JUDGES_MS / matches.length));
    }
    await wait(500);
  },

  async awards(mine) {
    for (const [i, award] of tv.night.awards.entries()) {
      tv.show = { award: i, up: false };
      draw();
      await wait(1200);                      // long enough to read what it's for
      if (mine !== run || !await tumble(award.team === null ? playerNames() : tv.night.teams, 1700, mine)) return;
      tv.show.up = true;
      land("", true);
      await wait(3000);
      if (mine !== run) return;
    }
  },

  async finalists(mine) {
    const { finalists } = tv.night;
    const each = Math.min(2400, FINALISTS_MS / finalists.length);   // a crowd of tied players goes quicker
    tv.show = { up: 0 };
    draw();
    await wait(900);
    if (mine !== run) return;            // skipped already
    while (tv.show.up < finalists.length) {
      if (!await tumble(playerNames(), each, mine)) return;
      tv.show.up++;
      land(`f${tv.show.up - 1}`, tv.show.up === finalists.length);
      await wait(each / 3);
      if (mine !== run) return;
    }
  },
};
