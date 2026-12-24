// Peril on the TV (SPEC §6). The laptop is plugged into the TV and mirrored,
// so this one page is both the big screen and the controls.
//
// Nothing here ever holds a response before it's revealed: the server only
// sends it after Reveal.
//
// Keys:  1-6 = that team buzzes   Space = reveal
//        R = right   W = wrong   N = no points   Esc = cancel a buzz   U = undo
// Game controllers (gamepad.js): each one is a team's buzzer or the judge,
// who moves around the buttons with the d-pad and presses them with A.

import { Live, h } from "/static/live.js";
import * as fx from "/static/fx.js";
import { setupGamepads, setServerPads } from "/static/gamepad.js";
import { ask, dialogOpen } from "/static/ask.js";
import { showTitle } from "/static/title.js";
import { phoneBadge, phonesChanged } from "/static/phones.js";
import { sounds, thinkUntil, stopThinking } from "/static/sounds.js";
import { gameLogo, winnerScreen } from "/static/brand.js";

const $ = (id) => document.getElementById(id);
const KEYS = { reveal: " ", right: "r", wrong: "w", noPoints: "n", clearBuzz: "Escape", undo: "u" };
const DIFFICULTIES = [
  ["easier", "Easier", "Early-round clues"],
  ["mixed", "Mixed", "Half early, half late"],
  ["harder", "Harder", "Late-round clues"],
];

let game = null;        // the latest Peril view from the server
let drawnKey = "";      // what's on screen, so typing in a box isn't wiped by a redraw
let busy = false;
let countdown = null;
let focusTeam = null;   // a just-added team, so its name box gets the cursor
let clueJustOpened = false;
let ddTeam = null;      // the team picked to play the Double Trouble on screen
let streak = { team: null, count: 0 };   // right answers in a row by one team
let lastSquare = { col: 0, row: 0 };       // the last square opened, so the judge's cursor returns near it
let boardShownAt = 0;   // when the board last appeared (see BOARD_PAUSE_MS)

// After the board comes back, squares ignore presses this long, so a quick
// double press on Right/Wrong can't open the next clue.
const BOARD_PAUSE_MS = 800;

// The same button press must not count twice: when the game moves on a step, the next
// step's button is often right where the last one was. Buttons ignore presses this long
// after a step, so a double press can't mark an answer nobody has heard yet.
const STEP_PAUSE_MS = 500;
let step = "";
let stepAt = 0;
const justMoved = () => performance.now() - stepAt < STEP_PAUSE_MS;
function noteStep() {
  const now = JSON.stringify([game?.id, game?.status, game?.clue?.id, game?.clue?.phase, game?.final?.phase]);
  if (now !== step) [step, stepAt] = [now, performance.now()];
}

// A press while a takeover (a cheer, a big X) is up only waves it away; it never also
// presses the button underneath, which the judge can't see yet.
function onlyClears() {
  if (fx.showing()) {
    fx.dismiss();
    return true;
  }
  return fx.justEnded() || justMoved() || championDue;
}
let championDue = false;   // the last cheer is up, the champion's screen comes next

// Server calls -----------------------------------------------------------------

async function act(action, extra = {}) {
  if (busy && action !== "buzz") return false;
  busy = action === "new";
  if (busy) showToast("Getting a board… (the first time downloads the clues, about a minute)", 60000);
  try {
    const res = await fetch("/api/peril", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, ...extra }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) showToast(body.message || "That didn't work.");
    else if (action === "new") hideToast();
    return res.ok;
  } catch {
    showToast("Can't reach the server.");
    return false;
  } finally {
    busy = false;
  }
}

let toastTimer = null;
function showToast(text, ms = 3500) {
  $("toast").textContent = text;
  $("toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(hideToast, ms);
}
function hideToast() {
  $("toast").classList.remove("show");
}

// Drawing ----------------------------------------------------------------------

// Teams are numbered 1, 2, 3...; each number has its own color (team-1 ... team-6 in styles.css).
const teamName = (team) => game.teams.find((t) => t.team === team).name;
const teamClass = (team) => `team-${team}`;
const buzzKeys = () => (game.teams.length > 1 ? `1–${game.teams.length}` : "1");
const money = (n) => (n < 0 ? `−$${Math.abs(n).toLocaleString()}` : `$${n.toLocaleString()}`);

function drawScores() {
  const buzzed = game?.clue?.buzzed;
  if (!game) return $("scores").replaceChildren();
  $("scores").style.setProperty("--teams", game.teams.length);
  // Three or more teams: each name over its score, so a long name (up to 16
  // letters) has the sign's whole width. Three teams get it a little bigger.
  $("scores").classList.toggle("many", game.teams.length > 2);
  $("scores").classList.toggle("three", game.teams.length === 3);
  $("scores").replaceChildren(
    gameLogo("Peril!"),
    ...game.teams.map((t) =>
      h("div", { class: `jp-score ${teamClass(t.team)}${buzzed === t.team ? " lit" : ""}` },
        h("div", { class: "jp-score-name" }, t.name),
        h("div", { class: `jp-score-value${t.score < 0 ? " neg" : ""}` }, money(t.score)))),
  );
}

// padDefault: where the judge's controller cursor lands when this screen appears.
function button(label, onClick, { key, kind = "", disabled = false, padDefault = false } = {}) {
  return h("button", { class: `btn ${kind}`, onclick: () => onlyClears() || onClick(), disabled, "data-pad-default": padDefault },
    label, key ? h("kbd", {}, key === " " ? "Space" : key === "Escape" ? "Esc" : key.toUpperCase()) : null);
}

function viewKey() {
  // Everything that changes what's drawn, minus the countdowns.
  return JSON.stringify(game && {
    ...game,
    final: game.final && { ...game.final, seconds_left: null },
    clue: game.clue && { ...game.clue, buzz_left: null, answer_left: null },
  });
}

function draw() {
  drawScores();
  const key = viewKey();
  if (key === drawnKey) return;
  drawnKey = key;
  noteStep();
  clearInterval(countdown);
  if (!(game?.status === "final" && game.final?.phase === "clue")) stopThinking();

  if (!game) return drawStart();
  if (game.status === "setup") return drawSetup();
  if (game.status === "board" && game.clue) return drawClue();
  if (game.status === "board") return drawBoard();
  if (game.status === "final") return drawFinal();
  return drawWinner();
}

function drawStart() {
  $("main").replaceChildren(
    h("div", { class: "jp-center" },
      h("h1", { class: "jp-big-title jp-logo-name lean" }, "Peril!"),
      h("p", { class: "jp-muted" }, "The famous quiz game. Real clues, six random categories. Two or more teams, buzzers on your phones."),
      difficultyPicker(game?.difficulty || "mixed", (d) => act("new", { difficulty: d }), "Pick a difficulty to make a board")),
  );
  $("controls").replaceChildren();
}

function difficultyPicker(current, onPick, label) {
  return h("div", { class: "jp-difficulty" },
    h("div", { class: "jp-label" }, label),
    h("div", { class: "jp-seg" },
      ...DIFFICULTIES.map(([value, name, hint]) =>
        h("button", { class: value === current ? "on" : "", onclick: () => onPick(value) },
          h("b", {}, name), h("small", {}, hint)))));
}

function drawSetup() {
  const canRemove = game.teams.length > game.min_teams;
  const nameBox = (t) =>
    h("div", { class: `jp-name-box ${teamClass(t.team)}` },
      h("span", { class: "jp-team-number" }, t.team),
      h("input", {
        value: t.name, maxlength: 16, "aria-label": `Team ${t.team} name`, "data-team": t.team,
        onfocus: (e) => e.target.select(),
        onchange: async (e) => {
          // A refused name (empty, taken) puts the old one back.
          if (!(await act("rename_team", { team: t.team, name: e.target.value }))) e.target.value = t.name;
        },
        onkeydown: (e) => e.key === "Enter" && e.target.blur(),
      }),
      phoneBadge(t.team),
      canRemove ? h("button", { class: "btn ghost small", title: `Remove ${t.name}`,
        onclick: () => act("remove_team", { team: t.team }) }, "✕") : null);
  const addTeam = async () => {
    if (await act("add_team")) focusTeam = game.teams.length + 1;
  };

  $("main").replaceChildren(
    h("div", { class: "jp-setup" },
      h("div", { class: "jp-setup-cats" },
        h("div", { class: "jp-label" }, "Categories (no clues are shown, so whoever sets up can play)"),
        h("div", { class: "jp-cat-list" },
          ...game.categories.map((c) =>
            h("div", { class: "jp-cat-row" },
              h("div", {}, h("div", { class: "jp-cat-name" }, c.name), c.note ? h("div", { class: "jp-cat-note" }, c.note) : null),
              h("button", { class: "btn ghost small", onclick: () => act("reroll", { col: c.col }), title: "Swap this category" }, "↻ Swap")))),
        difficultyPicker(game.difficulty, (d) => d !== game.difficulty && act("difficulty", { difficulty: d }), "Difficulty (changing it makes a new board)")),
      h("div", { class: "jp-setup-side" },
        h("div", { class: "jp-teams" },
          h("div", { class: "jp-label" }, "Teams"),
          h("div", { class: "jp-names" }, ...game.teams.map(nameBox)),
          game.teams.length < game.max_teams
            ? h("button", { class: "btn ghost small", onclick: addTeam }, "+ Add a team") : null),
        h("div", { class: "jp-buzz-join" },
          h("div", { class: "qr" }, h("img", { src: "/qr.svg?to=buzz", alt: "QR code for the phone buzzer" })),
          h("div", {},
            h("div", { class: "jp-label" }, "Phone buzzers"),
            h("div", { class: "jp-buzz-url", id: "buzz-url" }, ""),
            h("p", { class: "jp-muted" }, `Or the laptop keys: ${buzzKeys()}, by team number.`))))),
  );
  loadBuzzUrl();
  if (focusTeam) {
    document.querySelector(`input[data-team="${focusTeam}"]`)?.focus();
    focusTeam = null;
  }
  $("controls").replaceChildren(
    button("New board", () => act("new", { difficulty: game.difficulty }), { kind: "ghost" }),
    h("div", { class: "spacer" }),
    button("Start the game", () => act("start"), { padDefault: true }),
  );
}

async function loadBuzzUrl() {
  try {
    const info = await (await fetch("/api/info", { cache: "no-store" })).json();
    const el = $("buzz-url");
    // The whole address, http:// included: typed in without it, some phone
    // browsers (Samsung Internet) try https:// and can't connect.
    if (el) el.textContent = info.buzz_url;
  } catch {}
}

function drawBoard() {
  const cells = [];
  // Back on the board, the judge's controller cursor starts on the square nearest
  // the one just played (never on Final Peril or New board).
  let nearest = null, nearestDistance = Infinity;
  for (const c of game.categories) {
    c.clues.forEach((clue, i) => {
      const d = Math.abs(c.col - lastSquare.col) + Math.abs(i - lastSquare.row) * 1.01;
      if (!clue.done && d < nearestDistance) [nearest, nearestDistance] = [clue.id, d];
    });
  }
  for (const c of game.categories) {
    cells.push(h("div", { class: "jp-cell head", style: `grid-column:${c.col + 1};grid-row:1` },
      h("span", {}, c.name)));
    c.clues.forEach((clue, i) => {
      cells.push(clue.done
        ? h("div", { class: `jp-cell done${clue.won_by ? ` team-${clue.won_by}` : ""}`, style: `grid-column:${c.col + 1};grid-row:${i + 2}` },
          clue.won_by ? h("span", { class: "jp-won" }) : null)
        : h("button", { class: "jp-cell value", style: `grid-column:${c.col + 1};grid-row:${i + 2}`,
            "data-pad-default": clue.id === nearest,
            onclick: () => {
              // The board is drawn under the right/wrong takeover with the cursor
              // already on a square: a press then only waves the takeover away,
              // so nobody opens the next clue without seeing the board.
              if (fx.showing()) return fx.dismiss();
              if (fx.justEnded() || performance.now() - boardShownAt < BOARD_PAUSE_MS) return;
              lastSquare = { col: c.col, row: i };
              act("open", { clue_id: clue.id });
            } }, money(clue.value)));
    });
  }
  $("main").replaceChildren(h("div", { class: "jp-board" }, ...cells));
  boardShownAt = performance.now();
  $("controls").replaceChildren(
    button("Undo last score", () => act("undo"), { key: KEYS.undo, kind: "ghost", disabled: !game.can_undo }),
    h("div", { class: "jp-hint" }, game.clues_left ? `${game.clues_left} clues left · click one` : "Board cleared!"),
    h("div", { class: "spacer" }),
    button("New board", async () => (await sure("Throw away this board and the scores?", "Throw it away"))
      && act("new", { difficulty: game.difficulty }), { kind: "ghost" }),
    button("Final Peril", async () => (game.clues_left === 0
      || await sure(`Skip the ${game.clues_left} clues left and go to Final Peril?`, "Go to Final Peril")) && act("final"),
      { kind: game.clues_left ? "ghost" : "" }),
  );
}

function drawClue() {
  const c = game.clue;
  if (c.phase === "wager") return drawWager();
  const worth = c.double_trouble ? c.wager : c.value;   // what right or wrong is worth
  const status =
    c.phase === "open" ? h("div", { class: "jp-status open" }, "Buzzers open!", h("small", {}, `phones, controllers or keys ${buzzKeys()}`)) :
    c.phase === "buzzed" && c.double_trouble ? h("div", { class: `jp-status buzzed ${teamClass(c.buzzed)}` },
      `${teamName(c.buzzed)}: Double Trouble`, h("small", {}, `for ${money(c.wager)}, one answer, out loud`)) :
    c.phase === "buzzed" ? h("div", { class: `jp-status buzzed ${teamClass(c.buzzed)}` }, `${teamName(c.buzzed)} buzzed!`, h("small", {}, "one answer, out loud")) :
    h("div", { class: "jp-response" }, h("div", { class: "jp-label" }, "Correct response"), h("div", { class: "jp-response-text" }, c.response));

  $("main").replaceChildren(
    h("div", { class: "jp-clue", id: "clue" },
      h("div", { class: "jp-clue-head" }, h("span", {}, c.category),
        h("span", { class: "jp-clue-value" }, c.double_trouble ? `Double Trouble: ${money(c.wager)}` : money(c.value))),
      c.note ? h("div", { class: "jp-cat-note" }, c.note) : null,
      h("div", { class: `jp-clue-text${c.text.length > 160 ? " long" : ""}` }, c.text),
      status,
      c.phase !== "revealed"
        ? h("div", { class: `jp-clock${c.phase === "buzzed" ? ` ${teamClass(c.buzzed)}` : ""}`, id: "clock" },
            h("div", { class: "jp-clock-fill" }))
        : null),
  );
  if (c.phase === "open") startClock(c.buzz_left, c.buzz_seconds, () => {
    $("clue")?.querySelector(".jp-status")?.replaceChildren("Time's up!", h("small", {}, "Reveal when you're ready"));
    $("clue")?.querySelector(".jp-status")?.classList.replace("open", "closed");
  });
  if (c.phase === "buzzed") startClock(c.answer_left, c.answer_seconds, () => {});
  if (clueJustOpened) fx.clueOpened($("clue"));
  clueJustOpened = false;

  const controls = [];
  if (c.phase === "open") {
    controls.push(button("Reveal (nobody knows)", () => act("reveal"), { key: KEYS.reveal, kind: "ghost" }));
  } else if (c.phase === "buzzed") {
    controls.push(button(c.double_trouble ? "Change team or wager" : "Cancel buzz", () => act("clear_buzz"),
      { key: KEYS.clearBuzz, kind: "ghost" }),
      h("div", { class: "spacer" }), button("Reveal", () => act("reveal"), { key: KEYS.reveal, padDefault: true }));
  } else if (c.buzzed) {
    controls.push(h("div", { class: "jp-hint" }, `Was ${teamName(c.buzzed)} right?`), h("div", { class: "spacer" }),
      button(`Wrong  −${money(worth)}`, () => act("judge", { right: false }), { key: KEYS.wrong, kind: "bad" }),
      button(`Right  +${money(worth)}`, () => act("judge", { right: true }), { key: KEYS.right, kind: "good" }));
  } else {
    controls.push(h("div", { class: "spacer" }), button("No points, back to the board", () => act("no_points"), { key: KEYS.noPoints, padDefault: true }));
  }
  $("controls").replaceChildren(...controls);
}

// Double Trouble: the clue stays hidden while the laptop picks who plays it and their wager.
function drawWager() {
  const c = game.clue;
  const limits = Object.fromEntries(c.wager_limits.map((w) => [w.team, w]));
  if (!limits[ddTeam]) ddTeam = c.suggested_team ?? game.teams[0].team;
  const limit = limits[ddTeam];
  const send = () => {
    const wager = Number(input.value);
    if (!input.value || !Number.isInteger(wager)) return showToast("Type the wager as a whole number.");
    act("dd_wager", { team: ddTeam, wager });
  };
  // A redraw for something else (a phone renames its team) keeps the amount typed so far.
  const old = $("dd-wager");
  const typed = old && old.dataset.team === String(ddTeam) ? old.value : "";
  const input = h("input", {
    type: "number", inputmode: "numeric", step: 100, id: "dd-wager", "aria-label": "Wager",
    value: typed, "data-team": ddTeam,
    min: limit.min, max: limit.max, placeholder: "Amount",
    onkeydown: (e) => e.key === "Enter" && send(),
  });
  const pickTeam = (team) => {
    ddTeam = team;
    drawnKey = "";   // redraw with this team's limits
    draw();
  };

  $("main").replaceChildren(
    h("div", { class: "jp-clue jp-dd" },
      h("div", { class: "jp-dd-title" }, "Double Trouble"),
      h("div", { class: "jp-clue-head" }, h("span", {}, c.category), h("span", { class: "jp-clue-value" }, money(c.value))),
      c.note ? h("div", { class: "jp-cat-note" }, c.note) : null,
      h("div", { class: "jp-label" }, "Who's playing it?"),
      h("div", { class: "jp-dd-teams" },
        ...game.teams.map((t) => h("button", {
          class: `jp-dd-team ${teamClass(t.team)}${t.team === ddTeam ? " on" : ""}`, onclick: () => pickTeam(t.team),
        }, h("kbd", {}, t.team), t.name))),
      h("label", { class: "jp-dd-wager" }, h("span", {}, "Wager"), input,
        h("small", {}, `${money(limit.min)} to ${money(limit.max)} · controller: ◀ ▶ amount, A done`))),
  );
  input.focus();
  $("controls").replaceChildren(
    h("div", { class: "jp-hint" }, "Only this team answers. No buzzers."),
    h("div", { class: "spacer" }),
    button("Show the clue", send),
  );
}

// Yes/no on screen (a controller can't answer the browser's confirm()). The safe answer comes first.
const sure = (question, yes) => ask(question, [{ label: "Cancel", value: false }, { label: yes, value: true, kind: "bad" }]);

function drawFinal() {
  const f = game.final;
  const parts = [h("div", { class: "jp-label center" }, "Final Peril"), h("div", { class: "jp-final-cat" }, f.category)];
  const controls = [];
  if (f.phase === "category") {
    parts.push(h("p", { class: "jp-final-tip" }, "Each team writes a wager on paper, from $0 up to its score."),
      h("div", { class: "jp-final-limits" },
        ...game.teams.map((t) => h("div", { class: teamClass(t.team) }, `${t.name}: up to ${money(t.max_wager)}`))));
    controls.push(h("div", { class: "spacer" }), button("Show the clue", () => act("final_clue"), { padDefault: true }));
  } else {
    parts.push(h("div", { class: `jp-clue-text${f.text.length > 160 || f.phase === "revealed" ? " long" : ""}` }, f.text));
    if (f.phase === "clue") {
      parts.push(h("div", { class: "jp-timer", id: "timer" }));
      startCountdown(f.seconds_left, f.seconds);
      thinkUntil(Date.now() + f.seconds_left * 1000);
      controls.push(h("div", { class: "jp-hint" }, "Write your answer on paper."), h("div", { class: "spacer" }),
        button("Reveal", () => act("final_reveal"), { key: KEYS.reveal, padDefault: true }));
    } else {
      parts.push(h("div", { class: "jp-response" }, h("div", { class: "jp-label" }, "Correct response"), h("div", { class: "jp-response-text" }, f.response)),
        h("div", { class: "jp-final-entry" }, ...game.teams.map((t) => finalEntry(t, f))));
      controls.push(button("Undo last score", () => act("undo"), { kind: "ghost", disabled: !game.can_undo }));
    }
  }
  // Scoring one team redraws the page: keep what's typed for the others.
  const typed = Object.fromEntries([...document.querySelectorAll(".jp-final-team input")].map((el) => [el.dataset.team, el.value]));
  $("main").replaceChildren(h("div", { class: "jp-clue final" }, ...parts));
  for (const el of document.querySelectorAll(".jp-final-team input")) el.value = typed[el.dataset.team] ?? "";
  $("controls").replaceChildren(...controls);
}

function finalEntry(t, f) {
  const box = `jp-final-team ${teamClass(t.team)}`;
  if (f.scored.includes(t.team)) return h("div", { class: box }, h("b", {}, t.name), h("span", {}, "scored ✓"));
  const input = h("input", { type: "number", min: 0, max: t.max_wager, step: 100, placeholder: "Wager", inputmode: "numeric", "data-team": t.team });
  const send = (right) => {
    const wager = Number(input.value || 0);
    if (!Number.isInteger(wager) || wager < 0) return showToast("Type the wager as a whole number.");
    act("final_score", { team: t.team, wager, right });
  };
  return h("div", { class: box },
    h("b", {}, t.name), h("small", {}, `up to ${money(t.max_wager)} · ◀ ▶ then A`), input,
    button("Wrong", () => send(false), { kind: "bad small" }), button("Right", () => send(true), { kind: "good small" }));
}

// A bar that drains as the buzz window (or the answer time) runs out.
// Counted from the server's seconds left, so a refreshed screen shows the same time.
function startClock(secondsLeft, total, onDone) {
  const deadline = Date.now() + secondsLeft * 1000;
  const tick = () => {
    const el = $("clock");
    if (!el) return clearInterval(countdown);
    const left = Math.max(0, deadline - Date.now()) / 1000;
    el.style.setProperty("--left", `${(left / total) * 100}%`);
    el.classList.toggle("low", left <= 3);
    if (left === 0) {
      clearInterval(countdown);
      el.classList.add("up");
      if (secondsLeft > 0) sounds.timeUp();
      onDone();
    }
  };
  tick();
  countdown = setInterval(tick, 100);
}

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

function drawWinner() {
  const winners = game.teams.filter((t) => game.winners.includes(t.team));
  const ranked = [...game.teams].sort((x, y) => y.score - x.score);
  $("main").replaceChildren(
    winnerScreen(winners, "Peril champions", ranked.map((t) => `${t.name} ${money(t.score)}`).join(" · ")));
  // The game is over: the cursor starts on "Play again", and Undo asks first,
  // so pressing A to move on can't reopen Final Peril by accident.
  $("controls").replaceChildren(
    button("Undo last score", async () => (await sure("Undo the last score? This reopens Final Peril.", "Undo it"))
      && act("undo"), { kind: "ghost", disabled: !game.can_undo }),
    h("div", { class: "spacer" }),
    button("Play again (new board)", async () => {
      await act("new", { difficulty: game.difficulty });
      showTitle();                    // a new game opens on the title screen, like the first one
    }, { padDefault: true }),
  );
}

// Sounds on changes ------------------------------------------------------------

// Works out what just happened from the last two states, so the TV reacts the
// same whichever screen (laptop or phone) made it happen.
function playChanges(before, after) {
  if (!before || !after || before.id !== after.id) return;
  const was = before.clue, now = after.clue;
  const change = (t) => t.score - (before.teams.find((b) => b.team === t.team)?.score ?? t.score);
  const moved = after.teams.find((t) => change(t) !== 0);

  if (now?.phase === "open" && !was) clueJustOpened = true;
  if (now?.phase === "wager" && !was) {
    ddTeam = null;
    sounds.doubleTrouble();
    return fx.doubleTrouble();
  }
  if (now?.phase === "buzzed" && was?.phase === "wager") return;   // the Double Trouble team: no buzz
  if (now?.phase === "buzzed" && was?.phase !== "buzzed") {
    sounds.buzz(now.buzzed);
    return fx.buzz(now.buzzed, teamName(now.buzzed));
  }
  // A clue was just marked. (An undo puts the clue back on screen, so it never lands here.)
  if (was?.phase === "revealed" && !now) {
    if (!was.buzzed) {
      sounds.crickets();
      return fx.nobody();
    }
    if (moved && change(moved) > 0) return cheer(moved, change(moved), true);
    return boo(after.teams.find((t) => t.team === was.buzzed), moved ? -change(moved) : 0);
  }
  if (before.status === "setup" && after.status === "board") return sounds.gameStart();
  if (before.status === "board" && after.status === "final") {
    sounds.final();
    return fx.final();
  }
  // A team was scored. (An undo also moves the score, but there's nothing to cheer.)
  if (before.status === "final" && moved && after.final.scored.length > before.final.scored.length) {
    if (change(moved) > 0) cheer(moved, change(moved), false);
    else boo(moved, -change(moved));
  }
  if (before.status !== "done" && after.status === "done") {
    const winners = after.teams.filter((t) => after.winners.includes(t.team));
    championDue = true;
    setTimeout(() => {
      championDue = false;
      if (game?.id !== after.id || game.status !== "done") return;   // undone, or a new game already
      sounds.champion();
      fx.champion(winners.length === 1 ? winners[0].team : null, winners.map((t) => t.name).join(" & "));
    }, moved ? 1600 : 0);
  }
}

function cheer(team, amount, countsForStreak) {
  if (countsForStreak) {
    streak = streak.team === team.team ? { team: team.team, count: streak.count + 1 } : { team: team.team, count: 1 };
  }
  const count = countsForStreak ? streak.count : 1;
  sounds.rightAnswer(count >= 3);
  fx.right(team.team, team.name, amount, count);
}

function boo(team, amount) {
  if (streak.team === team.team) streak = { team: null, count: 0 };
  sounds.wrong();
  fx.wrong(team.team, team.name, amount);
}

// Keys -------------------------------------------------------------------------

document.addEventListener("keydown", (e) => {
  if (e.target.closest("input, textarea") || e.metaKey || e.ctrlKey || e.altKey || !game || dialogOpen()) return;
  const k = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  const c = game.clue;
  const onBoard = game.status === "board";
  // Number keys buzz for that team (also how USB arcade buttons that type a key work).
  const team = Number(k);
  if (/^[1-9]$/.test(k) && game.teams.some((t) => t.team === team)) {
    e.preventDefault();
    if (c?.phase === "open") act("buzz", { team });
    if (c?.phase === "wager") {
      ddTeam = team;
      drawnKey = "";
      draw();
    }
    return;
  }
  const press = {
    [KEYS.reveal]: () => (onBoard && c && c.phase !== "revealed" ? act("reveal")
      : game.final?.phase === "clue" ? act("final_reveal") : null),
    [KEYS.right]: () => c?.phase === "revealed" && c.buzzed && act("judge", { right: true }),
    [KEYS.wrong]: () => c?.phase === "revealed" && c.buzzed && act("judge", { right: false }),
    [KEYS.noPoints]: () => c?.phase === "revealed" && !c.buzzed && act("no_points"),
    [KEYS.clearBuzz]: () => c?.phase === "buzzed" && act("clear_buzz"),
    [KEYS.undo]: () => onBoard && !c && game.can_undo && act("undo"),
  }[k];
  if (press) {
    e.preventDefault();
    press();
  }
});

// Live updates -----------------------------------------------------------------

const live = new Live({
  onMessage: (msg) => {
    if (msg.type === "pads") return setServerPads(msg.pads);
    if (msg.type === "phones") {
      // Someone picked a team on their phone buzzer: say so while setting up.
      const joined = phonesChanged(msg, "peril");
      if (game?.status === "setup") for (const t of joined) showToast(`A phone joined ${teamName(t)}`);
      return;
    }
    if (msg.type !== "state") return;
    const before = game;
    game = msg.state.peril;
    playChanges(before, game);
    draw();
    addPickedTeams();
  },
  onStatus: (status) => $("banner").classList.toggle("show", status === "offline"),
});
live.start();
showTitle();

// Game controllers ---------------------------------------------------------------

let canQuit = false;
let pickedTeams = 0;   // the highest team number a controller picked

fetch("/api/info", { cache: "no-store" }).then((r) => r.json()).then((info) => { canQuit = info.can_quit; }).catch(() => {});

setupGamepads({
  teams: () => game?.teams || [],
  onBuzz: (team) => {
    if (game?.clue?.phase === "open" && game.teams.some((t) => t.team === team)) act("buzz", { team });
  },
  onRoles: (roles) => {
    pickedTeams = Math.max(0, ...roles.map((r) => (typeof r.role === "number" ? r.role : 0)));
    addPickedTeams();
  },
  canQuit: () => canQuit,
  onNewGame: async () => {
    if (await act("new", { difficulty: game?.difficulty || "mixed" })) showTitle();
  },
  onQuit: async () => {
    showToast("Closing Game Master…", 10000);
    await fetch("/api/quit", { method: "POST" }).catch(() => {});
  },
});

// A controller picked "Purple" (team 4) but the board has two teams: add teams up to it.
// Only while setting up, since teams are fixed once the game starts.
// Runs once per board and set of picks, so a late update can't add a team twice.
let addedFor = "";
async function addPickedTeams() {
  const key = `${game?.id}:${pickedTeams}`;
  if (game?.status !== "setup" || key === addedFor) return;
  if (busy) return setTimeout(addPickedTeams, 300);   // a new board is still on its way
  addedFor = key;
  const missing = Math.min(pickedTeams, game.max_teams) - game.teams.length;
  for (let i = 0; i < missing; i++) {
    if (!(await act("add_team"))) {
      addedFor = "";   // try again on the next update
      break;
    }
  }
}
