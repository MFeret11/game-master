// The phones, as the TV sees them: the judge's, and the players' buzzers.
//
// - The players' code: a card on the setup screens. Their phones are the main buzzers.
// - The judge's code: a card on the setup screens, and in the corner of the TV once a game
//   is over (an old game stays on the TV until the judge starts a new one). If the judge's
//   phone drops off mid-game it's one thin line, out of the way: it's usually back in
//   seconds. After a minute a small code joins it, so any phone can take over.
// - A badge next to each team with phone buzzers ("2 phones") that pops, with a
//   sound, when someone joins.
//
// The server sends {"type": "phones", "judges": 1, "changing_judge": false, "peril": {"1": 2},
// "survey": {...}} whenever a phone opens a page, picks a team, or drops off (see live.py).

import { h } from "/static/shared/live.js";
import { sounds } from "/static/shared/sounds.js";
import { addresses, codeFor } from "/static/shared/addresses.js";

let counts = {};          // this game's counts: team number -> phones
let seen = false;         // the first message only sets the counts, no pops

const label = (n) => (n === 1 ? "1 phone" : `${n} phones`);

// The badge for one team. Pages put it in their team boxes; it stays up to date.
export function phoneBadge(team) {
  const n = counts[team] || 0;
  return h("span", { class: `phones${n ? "" : " none"}`, "data-phones-team": team }, n ? `📱 ${label(n)}` : "");
}

// The judge's phone --------------------------------------------------------------------

const LOST_AFTER_MS = 5000;   // a phone that reconnects sooner than this was never gone
const CODE_AFTER_MS = 60000;  // away this long mid-game: someone else may need to scan
let judges = null;            // how many are on; null until the server says
let changing = false;         // someone chose Change judge, and the new one isn't here yet
let cornerCode = null;        // what the corner code would say now, one of CORNER_CODES
let lostTimer = 0;

const qr = (to, alt) => h("div", { class: "qr" }, h("img", { src: codeFor(to, info), "data-code": to, alt }));

// The whole address, http:// included: typed in without it, some phone browsers
// (Samsung Internet) try https:// and can't connect.
let info = null;
function fillUrls() {
  if (!info) return;
  for (const el of /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll("[data-url]"))) el.textContent = info[el.dataset.url];
  for (const el of /** @type {NodeListOf<HTMLImageElement>} */ (document.querySelectorAll("[data-code]"))) {
    const code = codeFor(el.dataset.code, info);
    if (el.getAttribute("src") !== code) el.src = code;
  }
}
addresses((now) => { info = now; fillUrls(); });

export function judgeCard() {
  setTimeout(fillUrls);
  // No code once the judge is here: a player scanning it would see every answer.
  if (judges) {
    return h("div", { class: "judge-join here", "data-judge-card": true },
      h("div", {}, h("h3", {}, "Judge is ready ✓"), h("p", {}, "They run the game from their phone."),
        h("p", { class: "or-controller" }, "Someone else hosting? Press X or Y on a controller.")));
  }
  return h("div", { class: "judge-join", "data-judge-card": true },
    qr("judge", "QR code for the judge's phone"),
    h("div", {},
      h("h3", {}, "Judge: scan this"),
      h("p", {}, "One person hosts and doesn't play. Players, don't scan: it shows the answers."),
      h("small", { "data-url": "judge_url" }, "")));
}

// The players' phones are the buzzers; a controller works too (gamepad.js).
export function playersCard() {
  setTimeout(fillUrls);
  const quarrel = document.body.classList.contains("quarrel");
  return h("div", { class: "judge-join players" },
    qr(quarrel ? "survey-buzz" : "buzz", "QR code for the players' phones"),
    h("div", {},
      h("h3", {}, "Players: scan this"),
      h("p", {}, "Pick your team. Your phone is your buzzer."),
      h("small", { "data-url": quarrel ? "survey_buzz_url" : "buzz_url" }, ""),
      h("p", { class: "or-controller" }, "Rather use a controller? Press Start on it.")));
}

// The teams with a phone on them, by number.
export const phoneTeams = () => Object.keys(counts).map(Number).filter((team) => counts[team]);

const CORNER_CODES = {
  playing: ["The judge's phone dropped off", "Open its page again to carry on"],
  over: ["Judge: scan this", "Host the next game from your phone."],
  changing: ["New judge: scan this", "The game is right where you left it."],
};

export const judgeOn = () => Boolean(judges);

// The page says where the game is: "playing", "over", or null when no corner code is
// wanted (the setup screens have their own).
export function judgeNeeded(when) {
  if (when !== cornerCode) {   // the words of a code already up, or on its way, are out of date
    document.querySelector(".judge-lost")?.remove();
    clearTimeout(lostTimer);
    lostTimer = 0;
  }
  cornerCode = when;
  checkJudge();
}

function checkJudge() {
  const missing = cornerCode && judges === 0;
  if (!missing) {
    clearTimeout(lostTimer);
    lostTimer = 0;
    document.querySelector(".judge-lost")?.remove();
  } else if (!lostTimer) {
    const code = changing && cornerCode === "playing" ? "changing" : cornerCode;
    lostTimer = setTimeout(() => {
      if (document.querySelector(".judge-lost")) return;
      const card = judgeCard();
      card.classList.add("judge-lost", code);
      if (code === "playing") setTimeout(() => {
        card.classList.add("long");
        card.querySelector("p").textContent = "Open its page again, or scan this";
      }, CODE_AFTER_MS);
      const [title, text] = CORNER_CODES[code];
      card.querySelector("h3").textContent = title;
      card.querySelector("p").textContent = text;
      delete card.dataset.judgeCard;
      document.body.append(card);
    }, changing ? 0 : LOST_AFTER_MS);
  }
}

// A "phones" message for this game. Returns the teams that just gained a phone.
export function phonesChanged(msg, game) {
  const now = Object.fromEntries(Object.entries(msg[game] || {}).map(([t, n]) => [Number(t), n]));
  const joined = seen ? Object.keys(now).map(Number).filter((t) => now[t] > (counts[t] || 0)) : [];
  counts = now;
  judges = msg.judges;
  if (changing !== msg.changing_judge) {   // a code already up says the wrong thing
    changing = msg.changing_judge;
    document.querySelector(".judge-lost")?.remove();
    clearTimeout(lostTimer);
    lostTimer = 0;
  }
  checkJudge();
  for (const el of document.querySelectorAll("[data-judge-card]")) el.replaceWith(judgeCard());   // setup and the team picker
  seen = true;
  for (const el of /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll("[data-phones-team]"))) {
    const team = Number(el.dataset.phonesTeam);
    el.replaceWith(phoneBadge(team));
  }
  for (const team of joined) {
    const el = document.querySelector(`[data-phones-team="${team}"]`);
    el?.classList.add("pop");
  }
  if (joined.length) sounds.lockIn();
  return joined;
}
