// Peril on the TV (SPEC §6): only the show. The judge runs the game from their phone
// (judge.js, judge_peril.js); the teams buzz with their phones (buzz.js), or
// controllers (gamepad.js).
//
// Nothing here ever holds a response before it's revealed: the server only sends it then.
//
// Keys:  1-6 = that team buzzes (also how USB arcade buttons that type a key work)

import { Live, h } from "/static/live.js";
import * as fx from "/static/fx.js";
import { setupGamepads, setServerPads, closeLobby, gameStarts, pickTeams, refreshPicker, rememberTeams } from "/static/gamepad.js";
import { dialogOpen } from "/static/ask.js";
import { showTitle, dismissTitle } from "/static/title.js";
import { phoneBadge, phonesChanged, judgeCard, playersCard, phoneTeams, judgeNeeded, judgeOn } from "/static/phones.js";
import { sounds, thinkUntil, stopThinking } from "/static/sounds.js";
import { gameLogo, winnerScreen } from "/static/brand.js";
import { backToNight, followNight, fromNight, NIGHT_TITLE_MS } from "/static/from_night.js";

const $ = (id) => document.getElementById(id);
const DIFFICULTY_NAMES = { easier: "Easier", mixed: "Mixed", harder: "Harder" };

/** @type {import("/static/types").Peril} */
let game = null;        // the latest Peril view from the server
let drawnKey = "";      // what's on screen, so typing in a box isn't wiped by a redraw
let countdown = null;
let clueJustOpened = false;
let streak = { team: null, count: 0 };   // right answers in a row by one team

// Server calls -----------------------------------------------------------------

// The TV only sends what the controllers do: buzzes, the teams they picked, and a new game.
async function act(action, extra = {}) {
  try {
    const res = await fetch("/api/peril", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, ...extra }),
    });
    return res.ok;
  } catch {
    showToast("Can't reach the server.");
    return false;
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
const money = (n) => (n < 0 ? `−$${Math.abs(n).toLocaleString()}` : `$${n.toLocaleString()}`);

function drawScores() {
  const buzzed = game?.clue ? game.clue.buzzed ?? game.clue.winner ?? game.clue.suggested_team : game?.status === "board" ? game.next_team : null;
  if (!game) return $("scores").replaceChildren();
  $("scores").style.setProperty("--teams", String(game.teams.length));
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
  if (!(game?.status === "final" && game.final?.phase === "clue")) stopThinking();

  judgeNeeded({ board: "playing", final: "playing", done: "over" }[game?.status] ?? null);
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
      h("p", { class: "jp-muted" }, "The famous quiz game."),
      judgeCard()));
}

function drawSetup() {
  $("main").replaceChildren(
    h("div", { class: "jp-setup" },
      h("div", { class: "jp-setup-cats" },
        h("div", { class: "jp-label" }, `Tonight's categories · ${DIFFICULTY_NAMES[game.difficulty]}`),
        h("div", { class: "jp-cat-list" },
          ...game.categories.map((c) =>
            h("div", { class: "jp-cat-row" },
              h("div", { class: "jp-cat-text" }, h("div", { class: "jp-cat-name" }, c.name), c.note ? h("div", { class: "jp-cat-note" }, c.note) : null)))),
        h("ul", { class: "jp-rules" },
          h("li", {}, "Pick a category and an amount. The judge reads the clue."),
          h("li", {}, "Wait for “Buzz in!”, then tap your phone. First one in answers."),
          h("li", {}, "Right wins the money. Wrong loses it, and another team can steal."))),
      h("div", { class: "jp-setup-side" },
        playersCard(),
        judgeCard(),
        h("div", { class: "jp-names" }, ...game.teams.map((t) =>
          h("div", { class: `jp-name-box ${teamClass(t.team)}` },
            h("span", { class: "jp-team-number" }, t.team), h("b", {}, t.name), phoneBadge(t.team)))))),
  );
}

function drawBoard() {
  const cells = [];
  for (const c of game.categories) {
    cells.push(h("div", { class: "jp-cell head", style: `grid-column:${c.col + 1};grid-row:1` },
      h("span", {}, c.name)));
    c.clues.forEach((clue, i) => {
      const place = `grid-column:${c.col + 1};grid-row:${i + 2}`;
      cells.push(clue.done
        ? h("div", { class: `jp-cell done${clue.won_by ? ` team-${clue.won_by}` : ""}`, style: place },
          clue.won_by ? h("span", { class: "jp-won" }) : null)
        : h("div", { class: "jp-cell value", style: place }, money(clue.value)));
    });
  }
  const next = game.teams.find((t) => t.team === game.next_team);
  $("main").replaceChildren(h("div", { class: "jp-turn-board" }, h("div", { class: "jp-board", style: `--columns:${game.categories.length};--rows:${game.categories[0].clues.length}` }, ...cells),
    h("div", { class: `jp-turn${next ? ` ${teamClass(next.team)}` : ""}` },
      game.clues_left === 0 ? "On to Final Peril!" : next ? `${next.name}, your pick: a category and an amount` : "Judge, which team goes first?")));
}

// The line under the clue: what's happening, for the players.
function clueStatus(c) {
  const status = (kind, big, small) => h("div", { class: `jp-status ${kind}` }, big, h("small", {}, small));
  const buzzing = `buzzed ${teamClass(c.buzzed)}`;
  if (c.phase === "reading") return status("closed", "Listen up", "Buzzers open once the judge has read it");
  if (c.phase === "open" && c.missed.length) {
    const others = game.teams.filter((t) => !c.missed.includes(t.team)).map((t) => t.name).join(", ");
    return status("open", "Steal it!", `${others}: buzz in for ${money(c.value)}`);
  }
  if (c.phase === "open") return status("open", "Buzz in!", "Tap your phone, or A, B, X or Y on a controller");
  if (c.phase === "buzzed" && c.double_trouble) return status(buzzing, `${teamName(c.buzzed)} plays for ${money(c.wager)}`, "one answer, out loud");
  if (c.phase === "buzzed") return status(buzzing, `${teamName(c.buzzed)} buzzed!`, "one answer, out loud");
  const worth = c.double_trouble ? c.wager : c.value;
  const result = c.winner ? [c.winner, `${teamName(c.winner)} +${money(worth)}`]
    : c.double_trouble && c.missed.length ? [c.missed[0], `${teamName(c.missed[0])} −${money(worth)}`] : [null, "Nobody got it"];
  return answerUp(c.response, h("div", { class: `jp-result${result[0] ? ` ${teamClass(result[0])}` : ""}` }, result[1]));
}

// The answer, the biggest thing on the screen.
const answerUp = (text, result = null) => h("div", { class: "jp-response" },
  h("div", { class: `jp-response-text${text.length > 45 ? " longer" : text.length > 22 ? " long" : ""}` }, text), result);

// Short clues fill the screen; once the answer is up, it's the answer's turn.
function clueSize(text, revealed) {
  if (revealed || text.length > 160) return " long";
  return text.length <= 70 ? " short" : text.length <= 115 ? " medium" : "";
}

function drawClue() {
  const c = game.clue;
  if (c.phase === "wager") return drawWager();
  $("main").replaceChildren(
    h("div", { class: "jp-clue", id: "clue" },
      h("div", { class: "jp-clue-head" }, h("span", {}, c.category),
        h("span", { class: "jp-clue-value" }, c.double_trouble ? "Double Trouble" : money(c.value))),
      c.note ? h("div", { class: "jp-cat-note" }, c.note) : null,
      h("div", { class: `jp-clue-text${clueSize(c.text, c.phase === "revealed")}` }, c.text),
      clueStatus(c),
      ["open", "buzzed"].includes(c.phase)
        ? h("div", { class: `jp-clock${c.phase === "buzzed" ? ` ${teamClass(c.buzzed)}` : ""}`, id: "clock" },
            h("div", { class: "jp-clock-fill" }))
        : null),
  );
  if (c.phase === "open") startClock(c.buzz_left, c.buzz_seconds, () => {
    $("clue")?.querySelector(".jp-status")?.replaceChildren("Time's up!");
    $("clue")?.querySelector(".jp-status")?.classList.replace("open", "closed");
  });
  if (c.phase === "buzzed") startClock(c.answer_left, c.answer_seconds, () => {});
  if (clueJustOpened) fx.clueOpened($("clue"));
  clueJustOpened = false;
}

// Double Trouble: the clue stays hidden while the judge enters the wager.
function drawWager() {
  const c = game.clue;
  const picker = c.wager_limits.find((w) => w.team === c.suggested_team);
  $("main").replaceChildren(
    h("div", { class: "jp-clue jp-dd" },
      h("div", { class: "jp-dd-title" }, "Double Trouble"),
      h("div", { class: "jp-clue-head" }, h("span", {}, c.category), h("span", { class: "jp-clue-value" }, money(c.value))),
      c.note ? h("div", { class: "jp-cat-note" }, c.note) : null,
      picker ? h("div", { class: `jp-status buzzed ${teamClass(picker.team)}` }, `${teamName(picker.team)} plays it alone`,
        h("small", {}, `Tell the judge your wager, up to ${money(picker.max)}`))
        : h("p", { class: "jp-final-tip" }, "The team that picked this square plays it alone. Tell the judge your wager.")));
}

function drawFinal() {
  const f = game.final;
  const parts = [h("div", { class: "jp-label center" }, "Final Peril"), h("div", { class: "jp-final-cat" }, f.category)];
  if (f.phase === "category") {
    parts.push(h("p", { class: "jp-final-tip" }, "Each team writes a wager on paper, from $0 up to its score."),
      h("div", { class: "jp-final-limits" },
        ...game.teams.map((t) => h("div", { class: teamClass(t.team) }, `${t.name}: up to ${money(t.max_wager)}`))));
  } else {
    parts.push(h("div", { class: `jp-clue-text${clueSize(f.text, f.phase === "revealed")}` }, f.text));
    if (f.phase === "clue") {
      parts.push(h("div", { class: "jp-timer", id: "timer" }), h("div", { class: "jp-label center" }, "Write your answer on paper"));
    } else {
      parts.push(answerUp(f.response));
    }
  }
  $("main").replaceChildren(h("div", { class: "jp-clue final" }, ...parts));
  if (f.phase === "clue") {
    startCountdown(f.seconds_left, f.seconds);
    thinkUntil(Date.now() + f.seconds_left * 1000);
  }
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
}

// Sounds on changes ------------------------------------------------------------

// Works out what just happened from the last two states. Undo runs these backwards,
// so each one checks where it came from: taking back a point is not a cheer.
/** @param {import("/static/types").Peril} before  @param {import("/static/types").Peril} after */
function playChanges(before, after) {
  if (!before || !after || before.id !== after.id) return;
  const was = before.clue, now = after.clue;
  const change = (t) => t.score - (before.teams.find((b) => b.team === t.team)?.score ?? t.score);
  const moved = after.teams.find((t) => change(t) !== 0);

  if (now && !was) {
    if (now.phase === "reading") clueJustOpened = true;
    if (now.phase === "wager") {
      sounds.doubleTrouble();
      fx.doubleTrouble();
    }
    return;
  }
  if (now && was) {
    if (now.missed.length > was.missed.length) {
      return boo(after.teams.find((t) => t.team === now.missed.at(-1)), moved ? -change(moved) : 0);
    }
    if (now.winner && !was.winner) return cheer(moved, change(moved), true);
    if (now.phase === "open" && was.phase === "reading") return sounds.lockIn();
    if (now.phase === "buzzed" && ["reading", "open"].includes(was.phase) && now.missed.length === was.missed.length) {
      sounds.buzz(now.buzzed);
      return fx.buzz(now.buzzed, teamName(now.buzzed));
    }
    return;
  }
  if (was?.phase === "revealed" && !was.winner && !was.missed.length) {
    sounds.crickets();
    return fx.nobody();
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
    setTimeout(() => {
      if (game?.id !== after.id || game.status !== "done") return;   // undone, or a new game already
      sounds.champion();
      fx.champion(winners);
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
  if (e.metaKey || e.ctrlKey || e.altKey || dialogOpen()) return;
  const team = Number(e.key);
  if (/^[1-9]$/.test(e.key) && game?.clue?.phase === "open" && game.teams.some((t) => t.team === team)) {
    e.preventDefault();
    act("buzz", { team });
  }
});

// Live updates -----------------------------------------------------------------

// No game yet: set one up with the usual settings, so the teams can join (phones or
// controllers) before the judge does. The judge can still change everything, and starts it.
let settingUp = false;
async function setUpFirstGame() {
  if (settingUp) return;
  settingUp = true;
  await act("new");
  settingUp = false;
}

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
    followNight(msg.state, "peril", live);
    const before = game;
    game = msg.state.peril;
    if (!game) setUpFirstGame();
    // The judge moved on: the title screen and the team picker step aside.
    if (before && game?.status !== before.status) {
      dismissTitle();
      if (before.status === "setup" && playing()) gameStarts();
      else if (game?.status !== "setup") closeLobby();
    }
    playChanges(before, game);
    draw();
    if (before && game?.status === "setup" && before.id !== game.id && before.status === "done") showTitle();
    if (before && game?.status === "setup" && before.id !== game.id) pickTeams();
    addPickedTeams();
    refreshPicker();
    if (playing()) rememberTeams();
  },
  onStatus: (status) => $("banner").classList.toggle("show", status === "offline"),
});
live.start();
showTitle();
if (fromNight) setTimeout(dismissTitle, NIGHT_TITLE_MS);

// Game controllers ---------------------------------------------------------------

let canQuit = false;
fetch("/api/info", { cache: "no-store" }).then((r) => r.json()).then((info) => { canQuit = info.can_quit; }).catch(() => {});
let picked = [];        // the team numbers the controllers picked
let justPicked = false; // they picked just now, so a team nobody is on can go
const playing = () => ["board", "final"].includes(game?.status);

setupGamepads({
  game: "peril",
  teams: () => game?.teams || [],
  playing,
  started: () => Boolean(game) && game.status !== "setup",
  onNewGame: async () => {
    if (!(await act("new", { difficulty: game.difficulty }))) showToast("No new game yet. Try again.");
  },
  joinCodes: () => [playersCard(), judgeCard()],
  onBuzz: (team) => {
    if (game?.clue?.phase === "open" && game.teams.some((t) => t.team === team)) act("buzz", { team });
  },
  onTeams: (teams) => {
    picked = [...new Set([...teams, ...phoneTeams()])];   // a team that's only on phones stays in
    justPicked = true;
    addedFor = "";
    addPickedTeams();
  },
  judgeOn,
  onChangeJudge: () => live.send({ type: "change_judge" }),
  canQuit: () => canQuit || fromNight,
  onQuit: async () => {
    if (fromNight) return backToNight();
    showToast("Closing Game Master…", 10000);
    await fetch("/api/quit", { method: "POST" }).catch(() => {});
  },
});

// The teams someone has joined are the ones that play, once controllers have picked: Blue and Purple, say, and not the empty
// Red between them. Only while setting up, since teams are fixed once the game starts.
// Runs once per board and set of picks, so the judge can still add or remove one after.
let addedFor = "";
async function addPickedTeams() {
  const key = `${game?.id}:${picked}`;
  if (game?.status !== "setup" || !picked.length || key === addedFor) return;
  addedFor = key;
  const drop_empty = justPicked;
  justPicked = false;
  if (await act("pick_teams", { teams: picked, drop_empty })) return;
  addedFor = "";         // try again on the next update
  justPicked = drop_empty;
}
