// Survey Showdown on the TV (gamemaster/survey.py). Like Jeopardy, this one
// page is both the big screen and the controls.
//
// The TV never gets an answer before it's up: the server leaves the words out.
// The judge reads them off the judge's card, a phone page (/card), and puts
// answers up from there. The tiles on the TV can be pressed too (by number),
// for a judge holding a paper list or once the round is over.
//
// Keys:  1, 2 = that team buzzes   X = strike   U = undo   Space = reveal a bonus answer
// Game controllers (gamepad.js): each one is a team's buzzer or the judge.

import { Live, h } from "/static/live.js";
import * as fx from "/static/fx.js";
import { setupGamepads, setServerPads } from "/static/gamepad.js";
import { ask, dialogOpen } from "/static/ask.js";
import { showTitle } from "/static/title.js";
import { phoneBadge, phonesChanged } from "/static/phones.js";
import { sounds, thinkUntil, stopThinking } from "/static/sounds.js";

const $ = (id) => document.getElementById(id);
const KEYS = { strike: "x", undo: "u", reveal: " " };
const TITLE = { src: "/static/title/survey.png", alt: "Survey Showdown" };
const BOARD_SLOTS = 8;            // two columns of four, like survey.MAX_ANSWERS
const MULTIPLIER_NAMES = { 2: "Double points", 3: "Triple points" };

let game = null;        // the latest Survey Showdown view from the server
let drawnKey = "";
let busy = false;
let countdown = null;
let flipping = new Set();   // ranks that just went up, so their tiles flip over

// Server calls -----------------------------------------------------------------

async function act(action, extra = {}) {
  if (busy && action !== "buzz") return false;
  busy = action !== "buzz";
  try {
    const res = await fetch("/api/survey", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, ...extra }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) showToast(body.message || "That didn't work.");
    return res.ok;
  } catch {
    showToast("Can't reach the server.");
    return false;
  } finally {
    if (action !== "buzz") busy = false;
  }
}

let toastTimer = null;
function showToast(text, ms = 3500) {
  $("toast").textContent = text;
  $("toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("show"), ms);
}

// Drawing ----------------------------------------------------------------------

const teamName = (team) => game.teams.find((t) => t.team === team)?.name ?? "";
const teamClass = (team) => `team-${team}`;
const other = (team) => 3 - team;

function button(label, onClick, { key, kind = "", disabled = false, padDefault = false } = {}) {
  return h("button", { class: `btn ${kind}`, onclick: onClick, disabled, "data-pad-default": padDefault },
    label, key ? h("kbd", {}, key === " " ? "Space" : key.toUpperCase()) : null);
}

const sure = (question, yes) => ask(question, [{ label: "Cancel", value: false }, { label: yes, value: true, kind: "bad" }]);

function drawScores() {
  if (!game) return $("scores").replaceChildren();
  const r = game.status === "rounds" ? game.round : null;
  // Lit: the team playing the board, or the one that buzzed on the face-off.
  const lit = r && r.phase !== "over" ? (r.phase === "steal" ? other(r.control) : r.control ?? r.buzzed) : null;
  $("scores").style.setProperty("--teams", 2);
  $("scores").replaceChildren(
    h("div", { class: "jp-logo sv-logo" }, "Survey", h("br"), "Showdown"),
    ...game.teams.map((t) =>
      h("div", { class: `jp-score ${teamClass(t.team)}${lit === t.team ? " lit" : ""}` },
        h("div", { class: "jp-score-name" }, t.name),
        h("div", { class: "jp-score-value" }, t.score.toLocaleString()))),
  );
}

function viewKey() {
  return JSON.stringify(game && { ...game, bonus: game.bonus && { ...game.bonus, seconds_left: null } });
}

function draw() {
  drawScores();
  const key = viewKey();
  if (key === drawnKey) return;
  drawnKey = key;
  clearInterval(countdown);
  if (!(game?.status === "bonus" && game.bonus.phase.startsWith("clock"))) stopThinking();

  if (!game) return drawStart();
  if (game.status === "setup") return drawSetup();
  if (game.status === "rounds") return drawRound();
  if (game.status === "bonus") return drawBonus();
  return drawWinner();
}

function drawStart() {
  $("main").replaceChildren(
    h("div", { class: "jp-center" },
      h("h1", { class: "jp-big-title" }, "Survey Showdown"),
      h("p", { class: "jp-muted big" }, "Two teams. Guess what most people said."),
      button("New game", () => act("new"), { padDefault: true })));
  $("controls").replaceChildren();
}

function drawSetup() {
  const nameBox = (t) =>
    h("div", { class: `jp-name-box ${teamClass(t.team)}` },
      h("span", { class: "jp-team-number" }, t.team),
      h("input", {
        value: t.name, maxlength: 16, "aria-label": `Team ${t.team} name`,
        onfocus: (e) => e.target.select(),
        onchange: async (e) => {
          if (!(await act("rename_team", { team: t.team, name: e.target.value }))) e.target.value = t.name;
        },
        onkeydown: (e) => e.key === "Enter" && e.target.blur(),
      }),
      phoneBadge(t.team));
  $("main").replaceChildren(
    h("div", { class: "jp-setup" },
      h("div", { class: "jp-setup-cats sv-rules" },
        h("div", { class: "jp-label" }, "How it goes"),
        h("ol", {},
          h("li", {}, "Face-off: one player from each team. First to buzz answers. Better answer wins the board."),
          h("li", {}, "That team guesses one at a time. Three strikes and the other team gets one guess to steal it all."),
          h("li", {}, "The last two rounds count double, then triple."),
          h("li", {}, "The winners can go for the bonus round: two players, five quick questions, 200 points.")),
        h("div", { class: "jp-difficulty" },
          h("div", { class: "jp-label" }, "Rounds"),
          h("div", { class: "jp-seg" },
            ...game.round_choices.map((n) =>
              h("button", { class: n === game.rounds ? "on" : "", onclick: () => n !== game.rounds && act("rounds", { rounds: n }) },
                h("b", {}, n))))),
        h("div", { class: "sv-join-bottom" },
          joinBox("survey-buzz", "Phone buzzers (players)", "survey_buzz_url",
            "Scan and pick your team. The two players at the face-off can buzz from their phones."))),
      h("div", { class: "jp-setup-side" },
        h("div", { class: "jp-teams" },
          h("div", { class: "jp-label" }, "Teams"),
          h("div", { class: "jp-names" }, ...game.teams.map(nameBox))),
        h("div", { class: "sv-join-bottom" }, joinBox("card", "Judge's card (the answers)", "card_url",
          "Judge only: open it on your phone and keep it to yourself.")))));
  $("controls").replaceChildren(h("div", { class: "spacer" }), button("Start the game", () => act("start"), { padDefault: true }));
}

// A QR code and address for a phone page: the players' buzzers, or the judge's card.
function joinBox(to, label, infoKey, note) {
  const url = h("div", { class: "jp-buzz-url" }, "");
  fetch("/api/info", { cache: "no-store" }).then((r) => r.json())
    .then((info) => { url.textContent = info[infoKey].replace(/^https?:\/\//, ""); }).catch(() => {});
  return h("div", { class: "jp-buzz-join" },
    h("div", { class: "qr" }, h("img", { src: `/qr.svg?to=${to}`, alt: `QR code: ${label}` })),
    h("div", {}, h("div", { class: "jp-label" }, label), url, h("p", { class: "jp-muted" }, note)));
}

function tile(a) {
  const col = a.rank <= BOARD_SLOTS / 2 ? 1 : 2;
  const row = ((a.rank - 1) % (BOARD_SLOTS / 2)) + 1;
  const style = `grid-column:${col};grid-row:${row}`;
  if (a.up) {
    return h("div", { class: `sv-tile up${a.scored ? "" : " unscored"}${flipping.has(a.rank) ? " flip" : ""}`, style },
      h("span", { class: "sv-tile-text" }, a.text), h("span", { class: "sv-tile-points" }, a.points));
  }
  // A hidden answer: its number. The judge can press it to put that answer up.
  return h("button", { class: "sv-tile hidden", style, onclick: () => act("reveal", { rank: a.rank }) },
    h("span", { class: "sv-tile-rank" }, a.rank));
}

function emptyTiles(count) {
  const out = [];
  for (let rank = count + 1; rank <= BOARD_SLOTS; rank++) {
    const col = rank <= BOARD_SLOTS / 2 ? 1 : 2;
    const row = ((rank - 1) % (BOARD_SLOTS / 2)) + 1;
    out.push(h("div", { class: "sv-tile empty", style: `grid-column:${col};grid-row:${row}` }));
  }
  return out;
}

function roundStatus(r) {
  if (r.phase === "faceoff") {
    return r.buzzed
      ? h("div", { class: `jp-status buzzed ${teamClass(r.buzzed)}` }, `${teamName(r.buzzed)} buzzed!`, h("small", {}, "answer out loud"))
      : h("div", { class: "jp-status open" }, "Face-off!", h("small", {}, "first to buzz answers"));
  }
  if (r.phase === "play") {
    return h("div", { class: `jp-status buzzed ${teamClass(r.control)}` }, `${teamName(r.control)} playing`,
      h("small", {}, "one guess at a time, around the team"));
  }
  if (r.phase === "steal") {
    return h("div", { class: `jp-status buzzed ${teamClass(other(r.control))}` }, `${teamName(other(r.control))}: steal it!`,
      h("small", {}, "talk it over, then one guess"));
  }
  const word = r.stolen ? "stole it" : "takes it";
  return h("div", { class: `jp-status buzzed ${teamClass(r.winner)}` }, `${teamName(r.winner)} ${word}`,
    h("small", {}, `${r.pot} points`));
}

function drawRound() {
  const r = game.round;
  const strikes = r.phase === "play" || r.phase === "steal" ? r.strikes : 0;
  $("main").replaceChildren(
    h("div", { class: "sv-round" },
      h("div", { class: "sv-head" },
        h("span", {}, `Round ${r.number} of ${r.of}`),
        MULTIPLIER_NAMES[r.multiplier] ? h("span", { class: "sv-mult" }, MULTIPLIER_NAMES[r.multiplier]) : null),
      h("div", { class: `sv-question${r.question.length > 70 ? " long" : ""}` }, r.question),
      h("div", { class: "sv-middle" },
        h("div", { class: "sv-board" }, ...r.answers.map(tile), ...emptyTiles(r.answers.length)),
        h("div", { class: "sv-side" },
          h("div", { class: "sv-bank" },
            h("div", { class: "jp-label" }, r.multiplier > 1 ? `Bank × ${r.multiplier}` : "Bank"),
            h("div", { class: "sv-bank-value" }, r.pot)),
          h("div", { class: "sv-strikes" },
            ...Array.from({ length: r.strikes_to_steal }, (_, i) => h("span", { class: i < strikes ? "on" : "" }, "✕"))))),
      roundStatus(r)));
  flipping = new Set();

  const undo = button("Undo", () => act("undo"), { key: KEYS.undo, kind: "ghost", disabled: !game.can_undo });
  const controls = [undo];
  if (r.phase === "faceoff") {
    if (r.can_swap) controls.push(button("Swap question", () => act("swap"), { kind: "ghost" }));
    controls.push(h("div", { class: "jp-hint" }, "Put answers up from the judge's card"), h("div", { class: "spacer" }),
      button("Miss ✕", () => act("strike"), { key: KEYS.strike, kind: "bad" }),
      ...game.teams.map((t) => button(`${t.name} plays`, () => act("control", { team: t.team }),
        { padDefault: t.team === (r.buzzed ?? 1) })));
  } else if (r.phase === "play") {
    controls.push(h("div", { class: "jp-hint" }, "Right answer: put it up from the card"), h("div", { class: "spacer" }),
      button("Strike ✕", () => act("strike"), { key: KEYS.strike, kind: "bad", padDefault: true }));
  } else if (r.phase === "steal") {
    controls.push(h("div", { class: "jp-hint" }, "On the board? Put it up from the card"), h("div", { class: "spacer" }),
      button("Steal missed ✕", () => act("strike"), { key: KEYS.strike, kind: "bad", padDefault: true }));
  } else {
    const hidden = r.answers.some((a) => !a.up);
    const last = r.number >= r.of;
    if (hidden) controls.push(button("Show the rest", () => act("reveal_rest"), { kind: "ghost" }));
    if (!last) {
      controls.push(button("End the game here", async () => (await sure("End the game after this round?", "End it")) && act("finish"),
        { kind: "ghost" }));
    }
    controls.push(h("div", { class: "spacer" }),
      button(last ? "Final scores" : "Next round", () => act("next"), { padDefault: true }));
  }
  $("controls").replaceChildren(...controls);
}

function drawWinner() {
  const winners = game.teams.filter((t) => game.winners.includes(t.team));
  const tie = winners.length > 1;
  $("main").replaceChildren(
    h("div", { class: "jp-center" },
      h("div", { class: "jp-label" }, tie ? "It's a tie!" : "Survey Showdown champions"),
      h("h1", { class: `jp-big-title ${tie ? "" : teamClass(winners[0].team)}` }, winners.map((t) => t.name).join(" & ")),
      h("p", { class: "jp-muted big" }, game.teams.map((t) => `${t.name} ${t.score}`).join(" · ")),
      h("p", { class: "jp-muted" }, `Bonus round: two players, five questions, ${game.bonus?.target ?? 200} points to win.`)));
  $("controls").replaceChildren(
    button("Undo", async () => (await sure("Undo? This goes back to the last round.", "Undo it")) && act("undo"),
      { kind: "ghost", disabled: !game.can_undo }),
    button("Play again", async () => {
      if (await sure("Start a new game? These scores go away.", "New game")) {
        if (await act("new")) showTitle(TITLE);
      }
    }, { kind: "ghost" }),
    h("div", { class: "spacer" }),
    ...winners.map((t, i) => button(`Bonus round: ${t.name}`, () => act("bonus", { team: t.team }), { padDefault: i === 0 })),
  );
}

// The bonus round ---------------------------------------------------------------

function drawBonus() {
  const b = game.bonus;
  const name = teamName(b.team);
  const player = b.player;
  const now = b.answering ?? b.scoring;   // the question being answered or revealed
  const slot = (said, number, p) => {
    if (!said) return h("div", { class: "sv-said empty" });
    if (said.points === null) return h("div", { class: "sv-said covered" });   // an answer is in, not shown yet
    return h("div", { class: `sv-said${said.points ? "" : " zero"}${justPicked === `${number}:${p}` ? " flip" : ""}` },
      h("span", {}, said.text ?? "Not on the board"), h("b", {}, said.points));
  };
  const rows = b.questions.map((q) =>
    h("div", { class: `sv-bonus-row${now === q.number ? " now" : ""}` },
      h("div", { class: "sv-bonus-q" }, q.question),
      slot(q.said[1], q.number, 1),
      slot(q.said[2], q.number, 2)));
  justPicked = null;

  const head = h("div", { class: "sv-bonus-head" },
    h("span", { class: teamClass(b.team) }, `${name}: bonus round`),
    h("span", { class: "sv-bonus-total" }, `${b.total}`, h("small", {}, ` / ${b.target}`)));

  const parts = [];
  const controls = [button("Undo", () => act("undo"), { key: KEYS.undo, kind: "ghost", disabled: !game.can_undo })];
  if (b.phase === "ready1" || b.phase === "ready2") {
    parts.push(h("div", { class: "sv-bonus-call" },
      b.phase === "ready1" ? "Player 1, you're up. Player 2: out of the room!" : "Bring player 2 back in!",
      h("small", {}, `${b.seconds[player]} seconds for five answers. The judge reads each question out loud` +
        " and taps the answers on the judge's card." + (player === 2 ? " Say something different from player 1." : ""))));
    controls.push(h("div", { class: "spacer" }), button("Start the clock", () => act("bonus_clock"), { padDefault: true }));
  } else if (b.phase === "clock1" || b.phase === "clock2") {
    parts.push(h("div", { class: "jp-timer sv-bonus-timer", id: "timer" }));
    startCountdown(b.seconds_left, b.seconds[player]);
    thinkUntil(Date.now() + b.seconds_left * 1000);
    controls.push(h("div", { class: "jp-hint" }, "Judge: tap each answer on your card as it's said"), h("div", { class: "spacer" }),
      button("Time's up", () => act("bonus_stop"), { padDefault: true }));
  } else if (b.phase === "judge1" || b.phase === "judge2") {
    const q = b.questions.find((x) => x.number === b.scoring);
    if (!q) {
      // Player 1's answers are all up: their total stays on screen until player 2 comes in.
      parts.push(h("div", { class: "sv-bonus-call" }, `Player 1: ${b.total} points`,
        h("small", {}, `Player 2 needs ${Math.max(b.target - b.total, 0)} more. Their answers get covered while they play.`)));
      controls.push(h("div", { class: "spacer" }), button("Bring in player 2", () => act("bonus_next"), { padDefault: true }));
    } else if (q.answers) {
      // Nothing recorded for this one during the clock: pick it now.
      const firstSaid = q.said[1]?.rank;
      parts.push(h("div", { class: "sv-bonus-pick" },
        h("div", { class: "jp-label" }, `Player ${player} said… (${q.question})`),
        h("div", { class: "sv-pick-list" },
          ...q.answers.map((a) => h("button", {
            class: "btn ghost", disabled: player === 2 && firstSaid === a.rank,
            onclick: () => act("bonus_pick", { rank: a.rank }),
          }, a.text)),
          h("button", { class: "btn bad", onclick: () => act("bonus_pick", { rank: null }), "data-pad-default": true },
            "Not on the board"))));
    } else {
      controls.push(h("div", { class: "jp-hint" }, `Answer ${q.number} of ${b.questions.length}`), h("div", { class: "spacer" }),
        button("Reveal", () => act("bonus_reveal"), { key: KEYS.reveal, padDefault: true }));
    }
  } else {
    parts.push(h("div", { class: `sv-bonus-call ${b.won ? "won" : ""}` },
      b.won ? `${name} did it!` : `So close: ${b.total} points`));
    controls.push(h("div", { class: "spacer" }), button("Play again", async () => {
      if (await act("new")) showTitle(TITLE);
    }, { padDefault: true }));
  }
  $("main").replaceChildren(h("div", { class: "sv-bonus" }, head, h("div", { class: "sv-bonus-rows" }, ...rows), ...parts));
  $("controls").replaceChildren(...controls);
}
let justPicked = null;

function startCountdown(secondsLeft, total) {
  const deadline = Date.now() + secondsLeft * 1000;
  const tick = () => {
    const left = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
    const el = $("timer");
    if (!el) return clearInterval(countdown);
    el.textContent = left ? `${left}` : "Time!";
    el.style.setProperty("--done", `${(1 - left / total) * 100}%`);
    el.classList.toggle("up", left === 0);
    if (left === 0) {
      clearInterval(countdown);
      if (secondsLeft > 0) sounds.timeUp();
    }
  };
  tick();
  countdown = setInterval(tick, 250);
}

// Sounds and takeovers on changes -------------------------------------------------

function playChanges(before, after) {
  if (!before || !after || before.id !== after.id) return;
  if (before.status === "setup" && after.status === "rounds") return sounds.gameStart();
  if (before.status === "rounds" && after.status === "done") {
    const winners = after.teams.filter((t) => after.winners.includes(t.team));
    sounds.champion();
    return fx.champion(winners.length === 1 ? winners[0].team : null, winners.map((t) => t.name).join(" & "));
  }
  if (before.status === "done" && after.status === "bonus") {
    sounds.final();
    return fx.final("Bonus", "Round!");
  }
  if (after.status === "rounds") roundChanges(before.round, after.round, after);
  if (after.status === "bonus" && before.status === "bonus") bonusChanges(before.bonus, after.bonus, after);
}

function roundChanges(was, now, after) {
  if (!was || !now || was.number !== now.number) return;
  const newlyUp = now.answers.filter((a) => a.up && !was.answers.find((b) => b.rank === a.rank)?.up);
  for (const a of newlyUp) flipping.add(a.rank);
  if (now.buzzed && !was.buzzed) {
    sounds.buzz(now.buzzed);
    return fx.buzz(now.buzzed, teamName(now.buzzed));
  }
  if (now.phase === "over" && was.phase !== "over" && now.winner) {
    const team = after.teams.find((t) => t.team === now.winner);
    if (now.steal_missed) sounds.strike();
    else sounds.ding();
    setTimeout(() => sounds.rightAnswer(now.stolen), now.steal_missed ? 700 : 300);
    return fx.right(team.team, team.name, now.pot, 1, now.stolen ? "Stolen!" : now.steal_missed ? "Safe!" : null);
  }
  const struck = now.strikes > was.strikes || now.faceoff_misses > was.faceoff_misses;
  if (struck) {
    sounds.strike();
    return fx.strike(now.phase === "faceoff" ? 1 : now.strikes);
  }
  if (now.phase === "steal" && was.phase !== "steal") {
    sounds.strike();
    return fx.strike(3);
  }
  if (newlyUp.length) sounds.ding();
}

function bonusChanges(was, now, after) {
  if (was.phase.startsWith("ready") && now.phase.startsWith("clock")) return sounds.gameStart();
  // An answer revealed: it flips up with a ding, or the strike buzz for nothing on the board.
  // (Not at the very end, when player 1's covered answers all come back at once.)
  if (now.phase !== "over" || was.phase === "judge2") {
    for (const q of now.questions) {
      const old = was.questions.find((x) => x.number === q.number);
      for (const p of [1, 2]) {
        if (q.said[p]?.points != null && old?.said[p]?.points == null && !(p === 1 && now.phase === "over")) {
          justPicked = `${q.number}:${p}`;
          if (q.said[p].points) sounds.ding();
          else sounds.strike();
        }
      }
    }
  }
  if (now.phase === "over" && was.phase !== "over") {
    const team = after.teams.find((t) => t.team === now.team);
    setTimeout(() => {
      if (now.won) {
        sounds.champion();
        fx.champion(team.team, team.name);
      } else {
        sounds.wrong();
      }
    }, 700);
  }
}

// Keys -------------------------------------------------------------------------

document.addEventListener("keydown", (e) => {
  if (e.target.closest("input, textarea") || e.metaKey || e.ctrlKey || e.altKey || !game || dialogOpen()) return;
  const k = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  const r = game.status === "rounds" ? game.round : null;
  if ((k === "1" || k === "2") && r?.phase === "faceoff" && !r.buzzed) {
    e.preventDefault();
    return act("buzz", { team: Number(k) });
  }
  if (k === KEYS.strike && r && r.phase !== "over") {
    e.preventDefault();
    return act("strike");
  }
  const b = game.status === "bonus" ? game.bonus : null;
  if (k === KEYS.reveal && b?.scoring && !b.questions.find((q) => q.number === b.scoring)?.answers) {
    e.preventDefault();
    return act("bonus_reveal");
  }
  if (k === KEYS.undo && game.can_undo && game.status !== "done") {
    e.preventDefault();
    return act("undo");
  }
});

// Live updates -----------------------------------------------------------------

const live = new Live({
  onMessage: (msg) => {
    if (msg.type === "pads") return setServerPads(msg.pads);
    if (msg.type === "phones") {
      // Someone picked a team on their phone buzzer: say so while setting up.
      const joined = phonesChanged(msg, "survey");
      if (game?.status === "setup") for (const t of joined) showToast(`A phone joined ${teamName(t)}`);
      return;
    }
    if (msg.type !== "state") return;
    const before = game;
    game = msg.state.survey;
    playChanges(before, game);
    draw();
  },
  onStatus: (status) => $("banner").classList.toggle("show", status === "offline"),
});
live.start();
showTitle(TITLE);

// Game controllers ---------------------------------------------------------------

let canQuit = false;
fetch("/api/info", { cache: "no-store" }).then((r) => r.json()).then((info) => { canQuit = info.can_quit; }).catch(() => {});

setupGamepads({
  teams: () => game?.teams || [],
  teamSlots: 2,
  onBuzz: (team) => {
    const r = game?.status === "rounds" ? game.round : null;
    if (r?.phase === "faceoff" && !r.buzzed) act("buzz", { team });
  },
  onRoles: () => {},
  onNewGame: async () => {
    if (await act("new")) showTitle(TITLE);
  },
  canQuit: () => canQuit,
  onQuit: async () => {
    showToast("Closing Game Master…", 10000);
    await fetch("/api/quit", { method: "POST" }).catch(() => {});
  },
});
