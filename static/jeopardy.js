// Jeopardy on the TV (SPEC §6). The laptop is plugged into the TV and mirrored,
// so this one page is both the big screen and the controls.
//
// Nothing here ever holds a response before it's revealed: the server only
// sends it after Reveal.
//
// Keys:  1-6 = that team buzzes   Space = reveal
//        R = right   W = wrong   N = no points   Esc = cancel a buzz   U = undo

import { Live, h } from "/static/live.js";
import * as fx from "/static/fx.js";

const $ = (id) => document.getElementById(id);
const KEYS = { reveal: " ", right: "r", wrong: "w", noPoints: "n", clearBuzz: "Escape", undo: "u" };
const DIFFICULTIES = [
  ["easier", "Easier", "Early-round clues"],
  ["mixed", "Mixed", "Half early, half late"],
  ["harder", "Harder", "Late-round clues"],
];

let game = null;        // the latest Jeopardy view from the server
let drawnKey = "";      // what's on screen, so typing in a box isn't wiped by a redraw
let busy = false;
let countdown = null;
let focusTeam = null;   // a just-added team, so its name box gets the cursor
let clueJustOpened = false;
let ddTeam = null;      // the team picked to play the Daily Double on screen
let streak = { team: null, count: 0 };   // right answers in a row by one team

// Server calls -----------------------------------------------------------------

async function act(action, extra = {}) {
  if (busy && action !== "buzz") return false;
  busy = action === "new";
  if (busy) showToast("Getting a board… (the first time downloads the clues, about a minute)", 60000);
  try {
    const res = await fetch("/api/jeopardy", {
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

// Sounds (made in the browser, no files) ----------------------------------------

let audio = null;
function beep(freq, seconds, type = "square", { at = 0, volume = 0.18, wobble = 0 } = {}) {
  try {
    audio = audio || new AudioContext();
    const start = audio.currentTime + at;
    const osc = audio.createOscillator();
    const gain = audio.createGain();
    osc.type = type;
    osc.frequency.value = freq;
    if (wobble) {   // vibrato, for the sad trombone
      const lfo = audio.createOscillator();
      const depth = audio.createGain();
      lfo.frequency.value = 6;
      depth.gain.value = wobble;
      lfo.connect(depth).connect(osc.frequency);
      lfo.start(start);
      lfo.stop(start + seconds);
    }
    gain.gain.setValueAtTime(volume, start);
    gain.gain.exponentialRampToValueAtTime(0.001, start + seconds);
    osc.connect(gain).connect(audio.destination);
    osc.start(start);
    osc.stop(start + seconds);
  } catch {}
}
const notes = (list, type, step, length) => list.forEach((f, i) => beep(f, length, type, { at: i * step }));
const sounds = {
  buzz: () => beep(880, 0.35),
  right: () => notes([523, 659, 784, 1047], "triangle", 0.09, 0.3),
  streak: () => notes([523, 659, 784, 1047, 1319, 1568], "square", 0.07, 0.25),
  // Wah, wah, wah, waaah.
  wrong: () => {
    [[392, 0], [370, 0.32], [349, 0.64]].forEach(([f, at]) => beep(f, 0.3, "sawtooth", { at, volume: 0.12 }));
    beep(330, 1.1, "sawtooth", { at: 0.96, volume: 0.12, wobble: 9 });
  },
  crickets: () => [0, 0.5, 1.2].forEach((at) =>
    [0, 0.07, 0.14].forEach((d) => beep(4200, 0.05, "sine", { at: at + d, volume: 0.05 }))),
  final: () => notes([392, 392, 523], "square", 0.22, 0.4),
  // A siren, for the Daily Double.
  dailyDouble: () => [0, 1, 2, 3, 4, 5].forEach((i) => beep(i % 2 ? 660 : 880, 0.22, "square", { at: i * 0.22, volume: 0.12 })),
  fanfare: () => notes([523, 659, 784, 659, 784, 1047], "square", 0.14, 0.35),
  timeUp: () => beep(440, 0.8, "triangle"),
};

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
  $("scores").classList.toggle("many", game.teams.length > 3);
  $("scores").replaceChildren(
    h("div", { class: "jp-logo" }, "Jeopardy!"),
    ...game.teams.map((t) =>
      h("div", { class: `jp-score ${teamClass(t.team)}${buzzed === t.team ? " lit" : ""}` },
        h("div", { class: "jp-score-name" }, t.name),
        h("div", { class: `jp-score-value${t.score < 0 ? " neg" : ""}` }, money(t.score)))),
  );
}

function button(label, onClick, { key, kind = "", disabled = false } = {}) {
  return h("button", { class: `btn ${kind}`, onclick: onClick, disabled },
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
  clearInterval(countdown);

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
      h("h1", { class: "jp-big-title" }, "Jeopardy!"),
      h("p", { class: "jp-muted" }, "Real clues, six random categories. Two or more teams, buzzers on your phones."),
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
    button("Start the game", () => act("start")),
  );
}

async function loadBuzzUrl() {
  try {
    const info = await (await fetch("/api/info", { cache: "no-store" })).json();
    const el = $("buzz-url");
    if (el) el.textContent = info.buzz_url.replace(/^https?:\/\//, "");
  } catch {}
}

function drawBoard() {
  const cells = [];
  for (const c of game.categories) {
    cells.push(h("div", { class: "jp-cell head", style: `grid-column:${c.col + 1};grid-row:1` },
      h("span", {}, c.name)));
    c.clues.forEach((clue, i) => {
      cells.push(clue.done
        ? h("div", { class: "jp-cell done", style: `grid-column:${c.col + 1};grid-row:${i + 2}` })
        : h("button", { class: "jp-cell value", style: `grid-column:${c.col + 1};grid-row:${i + 2}`,
            onclick: () => act("open", { clue_id: clue.id }) }, money(clue.value)));
    });
  }
  $("main").replaceChildren(h("div", { class: "jp-board" }, ...cells));
  $("controls").replaceChildren(
    button("Undo last score", () => act("undo"), { key: KEYS.undo, kind: "ghost", disabled: !game.can_undo }),
    h("div", { class: "jp-hint" }, game.clues_left ? `${game.clues_left} clues left · click one` : "Board cleared!"),
    h("div", { class: "spacer" }),
    button("New board", () => confirm("Throw away this board and the scores?") && act("new", { difficulty: game.difficulty }), { kind: "ghost" }),
    button("Final Jeopardy", () => (game.clues_left === 0 || confirm(`Skip the ${game.clues_left} clues left and go to Final Jeopardy?`)) && act("final"),
      { kind: game.clues_left ? "ghost" : "" }),
  );
}

function drawClue() {
  const c = game.clue;
  if (c.phase === "wager") return drawWager();
  const worth = c.daily_double ? c.wager : c.value;   // what right or wrong is worth
  const status =
    c.phase === "open" ? h("div", { class: "jp-status open" }, "Buzzers open!", h("small", {}, `phones, or keys ${buzzKeys()}`)) :
    c.phase === "buzzed" && c.daily_double ? h("div", { class: `jp-status buzzed ${teamClass(c.buzzed)}` },
      `${teamName(c.buzzed)}: Daily Double`, h("small", {}, `for ${money(c.wager)}, one answer, out loud`)) :
    c.phase === "buzzed" ? h("div", { class: `jp-status buzzed ${teamClass(c.buzzed)}` }, `${teamName(c.buzzed)} buzzed!`, h("small", {}, "one answer, out loud")) :
    h("div", { class: "jp-response" }, h("div", { class: "jp-label" }, "Correct response"), h("div", { class: "jp-response-text" }, c.response));

  $("main").replaceChildren(
    h("div", { class: "jp-clue", id: "clue" },
      h("div", { class: "jp-clue-head" }, h("span", {}, c.category),
        h("span", { class: "jp-clue-value" }, c.daily_double ? `Daily Double: ${money(c.wager)}` : money(c.value))),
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
    controls.push(button(c.daily_double ? "Change team or wager" : "Cancel buzz", () => act("clear_buzz"),
      { key: KEYS.clearBuzz, kind: "ghost" }),
      h("div", { class: "spacer" }), button("Reveal", () => act("reveal"), { key: KEYS.reveal }));
  } else if (c.buzzed) {
    controls.push(h("div", { class: "jp-hint" }, `Was ${teamName(c.buzzed)} right?`), h("div", { class: "spacer" }),
      button(`Wrong  −${money(worth)}`, () => act("judge", { right: false }), { key: KEYS.wrong, kind: "bad" }),
      button(`Right  +${money(worth)}`, () => act("judge", { right: true }), { key: KEYS.right, kind: "good" }));
  } else {
    controls.push(h("div", { class: "spacer" }), button("No points, back to the board", () => act("no_points"), { key: KEYS.noPoints }));
  }
  $("controls").replaceChildren(...controls);
}

// Daily Double: the clue stays hidden while the laptop picks who plays it and their wager.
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
  const input = h("input", {
    type: "number", inputmode: "numeric", step: 100, id: "dd-wager", "aria-label": "Wager",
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
      h("div", { class: "jp-dd-title" }, "Daily Double"),
      h("div", { class: "jp-clue-head" }, h("span", {}, c.category), h("span", { class: "jp-clue-value" }, money(c.value))),
      c.note ? h("div", { class: "jp-cat-note" }, c.note) : null,
      h("div", { class: "jp-label" }, "Who's playing it?"),
      h("div", { class: "jp-dd-teams" },
        ...game.teams.map((t) => h("button", {
          class: `jp-dd-team ${teamClass(t.team)}${t.team === ddTeam ? " on" : ""}`, onclick: () => pickTeam(t.team),
        }, h("kbd", {}, t.team), t.name))),
      h("label", { class: "jp-dd-wager" }, h("span", {}, "Wager"), input,
        h("small", {}, `${money(limit.min)} to ${money(limit.max)}`))),
  );
  input.focus();
  $("controls").replaceChildren(
    h("div", { class: "jp-hint" }, "Only this team answers. No buzzers."),
    h("div", { class: "spacer" }),
    button("Show the clue", send),
  );
}

function drawFinal() {
  const f = game.final;
  const parts = [h("div", { class: "jp-label center" }, "Final Jeopardy"), h("div", { class: "jp-final-cat" }, f.category)];
  const controls = [];
  if (f.phase === "category") {
    parts.push(h("p", { class: "jp-final-tip" }, "Each team writes a wager on paper, from $0 up to its score."),
      h("div", { class: "jp-final-limits" },
        ...game.teams.map((t) => h("div", { class: teamClass(t.team) }, `${t.name}: up to ${money(t.max_wager)}`))));
    controls.push(h("div", { class: "spacer" }), button("Show the clue", () => act("final_clue")));
  } else {
    parts.push(h("div", { class: `jp-clue-text${f.text.length > 160 || f.phase === "revealed" ? " long" : ""}` }, f.text));
    if (f.phase === "clue") {
      parts.push(h("div", { class: "jp-timer", id: "timer" }));
      startCountdown(f.seconds_left, f.seconds);
      controls.push(h("div", { class: "jp-hint" }, "Write your answer on paper."), h("div", { class: "spacer" }),
        button("Reveal", () => act("final_reveal"), { key: KEYS.reveal }));
    } else {
      parts.push(h("div", { class: "jp-response" }, h("div", { class: "jp-label" }, "Correct response"), h("div", { class: "jp-response-text" }, f.response)),
        h("div", { class: "jp-final-entry" }, ...game.teams.map((t) => finalEntry(t, f))));
      controls.push(button("Undo last score", () => act("undo"), { kind: "ghost", disabled: !game.can_undo }));
    }
  }
  $("main").replaceChildren(h("div", { class: "jp-clue final" }, ...parts));
  $("controls").replaceChildren(...controls);
}

function finalEntry(t, f) {
  const box = `jp-final-team ${teamClass(t.team)}`;
  if (f.scored.includes(t.team)) return h("div", { class: box }, h("b", {}, t.name), h("span", {}, "scored ✓"));
  const input = h("input", { type: "number", min: 0, max: t.max_wager, step: 100, placeholder: "Wager", inputmode: "numeric" });
  const send = (right) => {
    const wager = Number(input.value || 0);
    if (!Number.isInteger(wager) || wager < 0) return showToast("Type the wager as a whole number.");
    act("final_score", { team: t.team, wager, right });
  };
  return h("div", { class: box },
    h("b", {}, t.name), h("small", {}, `up to ${money(t.max_wager)}`), input,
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
  const tie = winners.length > 1;
  const ranked = [...game.teams].sort((x, y) => y.score - x.score);
  $("main").replaceChildren(
    h("div", { class: "jp-center" },
      h("div", { class: "jp-label" }, tie ? "It's a tie!" : "Jeopardy champions"),
      h("h1", { class: `jp-big-title ${tie ? "" : teamClass(winners[0].team)}` }, winners.map((t) => t.name).join(" & ")),
      h("p", { class: "jp-muted big" }, ranked.map((t) => `${t.name} ${money(t.score)}`).join(" · "))),
  );
  $("controls").replaceChildren(
    button("Undo last score", () => act("undo"), { kind: "ghost", disabled: !game.can_undo }),
    h("div", { class: "spacer" }),
    button("New board", () => act("new", { difficulty: game.difficulty })),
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
    sounds.dailyDouble();
    return fx.dailyDouble();
  }
  if (now?.phase === "buzzed" && was?.phase === "wager") return;   // the Daily Double team: no buzz
  if (now?.phase === "buzzed" && was?.phase !== "buzzed") {
    sounds.buzz();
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
  if (before.status === "board" && after.status === "final") {
    sounds.final();
    return fx.final();
  }
  if (before.status === "final" && moved) {
    if (change(moved) > 0) cheer(moved, change(moved), false);
    else boo(moved, -change(moved));
  }
  if (before.status !== "done" && after.status === "done") {
    const winners = after.teams.filter((t) => after.winners.includes(t.team));
    setTimeout(() => {
      sounds.fanfare();
      fx.champion(winners.length === 1 ? winners[0].team : null, winners.map((t) => t.name).join(" & "));
    }, moved ? 1600 : 0);
  }
}

function cheer(team, amount, countsForStreak) {
  if (countsForStreak) {
    streak = streak.team === team.team ? { team: team.team, count: streak.count + 1 } : { team: team.team, count: 1 };
  }
  const count = countsForStreak ? streak.count : 1;
  (count >= 3 ? sounds.streak : sounds.right)();
  fx.right(team.team, team.name, amount, count);
}

function boo(team, amount) {
  if (streak.team === team.team) streak = { team: null, count: 0 };
  sounds.wrong();
  fx.wrong(team.team, team.name, amount);
}

// Keys -------------------------------------------------------------------------

document.addEventListener("keydown", (e) => {
  if (e.target.closest("input, textarea") || e.metaKey || e.ctrlKey || e.altKey || !game) return;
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
    if (msg.type !== "state") return;
    const before = game;
    game = msg.state.jeopardy;
    playChanges(before, game);
    draw();
  },
  onStatus: (status) => $("banner").classList.toggle("show", status === "offline"),
});
live.start();
