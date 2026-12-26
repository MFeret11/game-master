// The phones, as the TV sees them: the judge's, and any used as backup buzzers.
//
// - The judge's code: a card on the setup screens, and in the corner of the TV if
//   the judge's phone drops off mid-game, so any phone can pick up where it left off.
// - A badge next to each team with phone buzzers ("2 phones") that pops, with a
//   sound, when someone joins.
//
// The server sends {"type": "phones", "judges": 1, "peril": {"1": 2}, "survey": {...}}
// whenever a phone opens a page, picks a team, or drops off (see app.py).

import { h } from "/static/live.js";
import { sounds } from "/static/sounds.js";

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
let judges = null;            // how many are on; null until the server says
let playing = false;
let lostTimer = 0;

const qr = (to, alt) => h("div", { class: "qr" }, h("img", { src: `/qr.svg?to=${to}`, alt }));

// The whole address, http:// included: typed in without it, some phone browsers
// (Samsung Internet) try https:// and can't connect.
let info = null;
async function fillUrls() {
  try {
    info ||= await (await fetch("/api/info", { cache: "no-store" })).json();
    for (const el of document.querySelectorAll("[data-url]")) el.textContent = info[el.dataset.url];
  } catch { /* the code still works */ }
}

export function judgeCard() {
  setTimeout(fillUrls);
  // No code once the judge is here: a player scanning it would see every answer.
  if (judges) {
    return h("div", { class: "judge-join here", "data-judge-card": true },
      h("div", {}, h("h3", {}, "Judge is ready ✓"), h("p", {}, "They run the game from their phone.")));
  }
  return h("div", { class: "judge-join", "data-judge-card": true },
    qr("judge", "QR code for the judge's phone"),
    h("div", {},
      h("h3", {}, "Judge: scan this"),
      h("p", {}, "One person hosts and doesn't play. Players, don't scan: it shows the answers."),
      h("small", { "data-url": "judge_url" }, "")));
}

export function backupBuzzers() {
  return h("div", { class: "jp-backup" }, qr(document.body.classList.contains("quarrel") ? "survey-buzz" : "buzz", "QR code for a phone buzzer"),
    h("span", {}, "Not enough controllers? Scan this to buzz from a phone."));
}

// The page says whether a game is being played: the corner code is only for then.
export function judgeNeeded(now) {
  playing = now;
  checkJudge();
}

function checkJudge() {
  const missing = playing && judges === 0;
  if (!missing) {
    clearTimeout(lostTimer);
    lostTimer = 0;
    document.querySelector(".judge-lost")?.remove();
  } else if (!lostTimer) {
    lostTimer = setTimeout(() => {
      if (document.querySelector(".judge-lost")) return;
      const card = judgeCard();
      card.classList.add("judge-lost");
      card.querySelector("h3").textContent = "The judge's phone dropped off";
      card.querySelector("p").textContent = "Open its page again, or scan this. The game is right where you left it.";
      delete card.dataset.judgeCard;
      document.body.append(card);
    }, LOST_AFTER_MS);
  }
}

// A "phones" message for this game. Returns the teams that just gained a phone.
export function phonesChanged(msg, game) {
  const now = Object.fromEntries(Object.entries(msg[game] || {}).map(([t, n]) => [Number(t), n]));
  const joined = seen ? Object.keys(now).map(Number).filter((t) => now[t] > (counts[t] || 0)) : [];
  counts = now;
  judges = msg.judges;
  checkJudge();
  document.querySelector("[data-judge-card]")?.replaceWith(judgeCard());
  seen = true;
  for (const el of document.querySelectorAll("[data-phones-team]")) {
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
