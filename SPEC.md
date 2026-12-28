# Game Master — Spec

Status: built so far are the TV lobby and joining (M0, 2026-10-31), Peril (§6), Household Quarrel and Cabinet of Challenge. The night itself (teams, hat, rounds, scores) was replanned on 2026-12-28, after a party where it ran by hand, and is not built yet.

## 1. The pitch

Game Master is an annual party: eight to twenty-some friends, a costume theme, about ten rounds through the night, and one overall winner who takes the trophy (and a dip in the ocean).

Left alone, a party plays the games everyone already knows, because nobody has to explain or organize them. The ones people talk about afterwards are the odd little contests: mental division, a pencil sharpened to the end, the best paper airplane. This app makes those as easy to start as flip cup:

- **The hat.** Two pools, one of players and one of games. Each round the app draws from both and the TV says who plays what.
- **The rhythm.** A group game, a break, a round of challenges, a break. People wander off to talk, and know when to come back.
- **The score.** Someone taps who won. The TV shows what's still being played, everyone's score and how many rounds are left.
- **The judges.** For a story or a dance, the app picks three judges and they vote in secret.

## 2. Goals and non-goals

**Goals**
- A challenge takes no organizing: names, game, a one-line rule and anything it needs (a timer, a prompt) are on the TV.
- Half the room can play at once, in several challenges, and the TV keeps them straight.
- **One tablet by the TV is enough to run the night.** Phones can do everything the tablet can, but nobody needs one.
- Players and games can be added at any time.
- Nothing is lost if a screen refreshes, a phone locks, the Wi-Fi drops or the server restarts.
- Ends with exactly one individual winner.

**Non-goals**
- Playing the contests on a screen. They happen in person. Peril, Household Quarrel and Cabinet of Challenge are the exceptions.
- Showing written entries on the TV. Stories and poems are read aloud.
- Accounts, cloud hosting, or anything reachable from the internet.
- Drinking-game content. A group's own list can hold anything, but the starter list leans non-drinking.

## 3. The night, step by step

1. **Set up.** Open Game Master on the TV. It shows a code to join. Put the tablet next to it.
2. **Fill the pools.** Guests type their names on the tablet or their own phone, and anyone can add someone else. The game pool is already loaded (§5.2).
3. **Teams.** Two captains draft their teams (§5.3), then come the flags and the flag ceremony. Teams are only for the group games.
4. **Rounds.** Ten by default, alternating (§5.4):
   - **Group game:** the whole room, team against team. The TV says *"Round 1: Flip Cup"*.
   - **Break:** a 10-minute countdown.
   - **Challenges:** everyone gets one small contest, in two waves. While one wave plays, the other watches and judges.
   - **Break,** and around again.
5. **The final.** The top scorers play one last game for the trophy (§5.8).
6. **The end.** The TV crowns the Game Master. Trophy, ocean.

## 4. Roles and screens

| Screen | Where | What it shows |
|---|---|---|
| **TV** (`/tv`) | Full screen on the TV | The round: who plays what, what's still going, scores, rounds left, the break countdown. Display only. |
| **Tablet** | By the TV | Add a name, tap who won, vote as a judge. Goes back to its first screen after each use, ready for the next person. |
| **Phone** (`/`) | Anyone who wants one | The same as the tablet, for one player: your next match, "who won?", your judge's vote. Also the scoreboard, for when a game has the TV. |
| **Party controls** | Tablet and phones, one tap away | Next round, breaks, redraws, teams, add games, fix a result. |

There's no single host: anyone can use the party controls. The TV announces what was done, and every action can be undone.

Peril and Household Quarrel keep their judge, who runs the game from a phone (§6.3).

## 5. Features

### 5.1 Joining and reconnecting

The hard requirement: **refreshing never breaks anything.**

- On join, the server gives the phone a random player token. The phone keeps it in `localStorage` and a cookie.
- The server holds all game state. A phone holds nothing but its token; on every (re)connect it gets a full snapshot and draws the right screen from it.
- WebSocket connections reconnect automatically with backoff. While disconnected, the phone shows a small "Reconnecting…" banner, not an error page.
- If the token is lost (new browser, cleared data), the player taps their name in a "Rejoin as…" list. The TV shows "Sam rejoined", so a mix-up is visible. Anyone can undo it.
- Opening the app in a second tab is fine: both stay in sync, and taps from either count once.
- A phone that locks or goes quiet stays in the game. Players are never dropped for being offline; going to bed is a separate, deliberate step (§5.9).
- The TV page reconnects the same way. Closing and reopening it loses nothing.
- **Laptop restart:** the server writes state to a small SQLite file on every change (a few writes per round, nothing chatty). On restart, everything comes back: players, teams, scores, games in progress.
- `start.command` runs the server under `caffeinate` so the Mac doesn't sleep and drop everyone.

### 5.2 The pools

**Players.** Anyone in the pool and awake is drawn. A guest who arrives late is added the same way and plays from the next round.

**Games.** Each game has:
- a name and a description short enough to read off the TV;
- **group or challenge:** the whole room, or a small contest;
- for a challenge, **the formats it allows:** 1v1, 2v2 or free-for-all, with a smallest and largest number of players;
- **how it's decided:** played out (somebody clearly wins) or judged (§5.6);
- optionally, **what the TV should run for it:** a timer, a writing clock, or a prompt drawn from a list (a story title, a division problem);
- optionally, rule versions. For drinking games the non-drinking one is the default.

Examples:

| Game | Kind | Formats | Decided | On the TV |
|---|---|---|---|---|
| Flip cup | group | team vs team | played | name only |
| Household Quarrel | group | team vs team | the app | the game itself |
| Mental division | challenge | 1v1 | played | a problem |
| Pencil sharpening | challenge | 1v1, free-for-all | played | a stopwatch |
| Short story | challenge | 1v1, free-for-all | judged | a title and a writing clock |
| Cabinet of Challenge | challenge | 1v1, 2v2, free-for-all | played | the cabinet |

**A game leaves the pool once it's played.** When a pool can't fill a round, its played games go back in and the TV says so.

**How many games it takes.** With 18 players, a challenge round of only 1v1s uses nine games, so five rounds would use 45. Mixing in 2v2s and free-for-alls brings that to about 30. The starter list needs to grow to match.

The list is a plain file (`data/games.yaml`), and games can be added from the party controls mid-party. The repo ships a generic starter list. A group's own list lives in `data/`, which isn't committed.

### 5.3 Teams

Two teams, as the party has always done it. More are possible; the draft works the same way.

**Teams are only for the group games.** Challenges ignore them: teammates can be drawn against each other.

1. **Captains:** tap two names, or **Random**.
2. **Coin flip** on the TV for who picks first.
3. **Snake draft:** A, B, B, A, A, B… The captain calls a name and anyone taps it. **Undo** takes back a pick.
4. **Names and colors.** Each captain names their team and picks a color. Peril and Household Quarrel use the same names.
5. **Flags.** Teams make them by hand while the TV counts down, then present them to the room as the TV announces each team. Ceremony only, no points. A photo of the flag can be the team's banner on the TV.

**Late arrivals** go to the smaller team. Anyone can be moved between teams; points belong to people, so a move changes nobody's score.

### 5.4 Rounds

- Ten rounds by default, alternating group game and challenges, starting with a group game. Rounds can be added or dropped during the night.
- The order is fixed so people learn it. What's random is the game and the opponent.
- **Next round** draws it. The TV reveals the draw, then shows the round until it's done.

**A group round** draws one game from the group pool. A game can be pinned to a round (flip cup to round 1), or picked by hand instead of drawn.

**A challenge round** gives every awake player exactly one match:
1. The app shuffles the players and draws games until everyone has one. Any two people can meet; it avoids pairs who already have.
2. Every game drawn is different. With an odd number of players, one match is a free-for-all of three or more, or a 2v1 if no free-for-all is left.
3. Matches are split into **two waves** of about the same number of players. The first wave plays while the second watches and judges, then they swap.
4. Limits: two judged matches per wave, so there are enough judges, and one Cabinet of Challenge match per round, because it takes over the TV. Phones and the tablet still show the round meanwhile.

**Redraws.** Each player gets one for the night. It swaps their match's game for another that fits, with the same opponent, and puts the refused game back in the pool.

**The TV during challenges** (made-up names):

```
 ROUND 4 of 10 · CHALLENGES                      wave 1 · 3 of 5 done
   Sam vs Jordan         Paper airplane          Jordan won
   Alex vs Casey         Short story             judges: Riley, Drew, Quinn
   Morgan vs Taylor      Pencil sharpening       playing
 UP NEXT
   Riley vs Drew         Mental division
 SCORES   Jordan 3 · Sam 2 · Alex 2 · ...
```

**Breaks.** Once the last result is in, a 10-minute countdown starts on the TV, with the scores. **5 more minutes** and **Start now** change it. One slow match doesn't hold up the room: anyone can start the break, and that match can still be reported later.

**How long it takes.** A group game of about 20 minutes, challenges of about 25 and two breaks make 65 minutes, so ten rounds take about five and a half hours.

### 5.5 Reporting who won

- When a match is over, someone taps the winner: a player in it, or anyone else, on the tablet or a phone. One tap settles it. **Tie** is there where it makes sense.
- The TV announces it. A wrong tap can be undone or changed, any time.
- A free-for-all has one winner.
- Peril and Household Quarrel report their own result.
- A match can be cancelled if it can't be played; its players get another draw.

### 5.6 Judged games

1. When the wave is drawn, the app picks **three judges** for each judged match from the people who aren't playing in it, favoring those who have judged least. The TV shows their names. If fewer than three are free, the room decides and someone taps the winner.
2. The players make their entry, then perform it as soon as it's ready. Judges and anyone else gather for it.
3. Each judge votes on the tablet or their phone: tap your name, tap the winner. The screen then clears for the next judge. The name only makes sure nobody votes twice.
4. **Votes are secret.** Once all three are in, the TV announces the winner only, never the count: a 3–0 would give everyone's vote away. No screen shows who voted for whom.
5. Three judges can only tie in a free-for-all. Then the room decides.

### 5.7 Scoring

- **One point per win.** In a group game everyone on the winning team gets it; in a 2v2 both winners do. A tie gives nobody a point.
- Everyone plays every round, so everyone has the same number of chances.
- Scores are added up from the results each time, so fixing one result fixes everything.

### 5.8 The final

- **Who's in:** everyone tied for first. If one person leads alone, they face everyone in second place.
- **The game:** the finalists agree on one, or the app draws one that suits their number.
- **Winner takes all.** The winner of the final is the Game Master, whatever the points say. A tie means another game between those tied.

### 5.9 Going to bed

- **I'm out,** tapped by the player or anyone else, takes them out of the draw. They keep their points, and one tap brings them back for the next round.
- If a team gets thin, move people across (§5.3).

### 5.10 Later

Not in the first version: calling someone out to a challenge, guessing winners before a round, player titles ("Smarty Pants" for whoever wins the brainy games; it needs a type on each game), and a board-game look for the scoreboard.

## 6. Peril

Peril was built first (decided 2026-11-22), because trivia is the part of the night that's hard to do without an app. It works on its own; M2 brings it into the night's teams and scores.

### 6.1 Where the clues come from

- A public dataset of real quiz-show clues ([jwolle1/jeopardy_clue_dataset](https://github.com/jwolle1/jeopardy_clue_dataset), about 554,000 clues, 1984–2026). Every clue is an open question with a real category and dollar value, mostly cleaned of clues that need pictures or audio; the import drops the ones that slipped through, by their wording ("seen here").
- The app downloads the file the first time it's needed and keeps it in `data/` (gitignored). No clues are ever committed to the repo.
- Multiple-choice trivia sites (Open Trivia DB, The Trivia API) were tried and rejected: their questions are written for multiple choice, and the ones left after filtering were often ambiguous or obscure.
- The public demo (M4) uses a small sample board written for the repo, not dataset clues.

### 6.2 Making a board

- **New board** picks 5 categories, each from one real episode. **Easier** (the default since the 2026-12-25 test night, when first-round clues proved too hard) draws from a hand-picked easy list, mostly the show's kids' games; **Mixed** is three of those and two first-round; **Harder** is first and second round, seasons from 2015 on.
- The board is **5 categories of 4 clues** (20 in all; the show's 30 ran long on the test night), $200 to $800 whatever they were on air. The hardest clue of each real category is left out.
- Before play, the board setup shows **category names only**, never clues, and any category can be re-rolled. Whoever sets it up can still play.
- The board is saved in the database when play starts, so a refresh or restart never loses it.

### 6.3 Playing

- **Two to six teams**, named at the start (default *Team 1*, *Team 2*; add or remove teams before the board starts, rename any time). Scores are per team, shown on the TV.
- **A judge runs the game from their phone** (`/judge`): someone who hosts and doesn't play (decided 2026-12-25, after a test night where the job was split between a controller, the TV and a phone). The TV only shows the game. The page has the clue and its response, one instruction and one big button per step, and follows the TV from game to game.
- The judge opens a square: the TV shows the clue, with the buzzers closed while the judge reads it out. Then the judge opens the buzzers for 15 seconds.
- **Buzzers:** the first team in locks the others out; the server refuses early and late buzzes. Ways to buzz:
  - a phone buzzer page (`/buzz`), the main way: pick your team, one big button (decided 2026-12-28, after a party played on phones: the page now keeps the screen on, which was why controllers used to come first);
  - a game controller (any face button), for anyone who'd rather: press Start on it to join;
  - keys `1`–`6` on the TV's computer (by team number), for arcade buttons that type a key;
  - the judge taps the team that was first, any time, if a buzzer fails.
- The team that buzzed gives **one** answer out loud, with a 16-second clock on screen (shown only; the judge decides). **Right** (+value) puts the response on the TV. **Wrong** (−value) opens a **steal**: the other teams get a fresh 15 seconds, one answer each. Once every team has missed, or the judge says nobody knows, the response goes up.
- **Mistakes:** the judge is performing, so slips are expected. Anything the room can't un-see (a square, an answer) takes two taps in two places; a tap right after a step doesn't count; **Undo** steps back exactly one thing, on any step, and says what it will be, even a new game started by accident; **Fix a score** adds or takes away points by hand.
- **Double Troubles:** two per board, in different columns, never in the top row and more often in the lower ones; hidden from every screen until picked. The team whose turn it was plays it (the judge says who goes first, then the last team to get one right picks; either can be changed), and the judge enters its wager: $5 up to the team's score, or up to $1,000 if that's more. The clue then shows with no buzzers and no steal, and right or wrong is worth the wager.
- **Final Peril** (from the same dataset): each team writes a wager and an answer on paper; the judge enters both after the reveal, one team at a time.

## 7. Tech

- **Server:** Python 3, FastAPI, Uvicorn, WebSockets. One process. The database (§7.1) is the source of truth: every action is one transaction, then the new state goes out to the screens.
- **Pages:** plain HTML, CSS and JavaScript. No build step, no framework.
- **One state, many views:** every change goes through the server, which bumps a version number and sends the new state (or a small update) to every screen. A screen that misses updates simply asks for a full snapshot.
- **Running on the Mac:** `start.command` (double-click) uses [uv](https://docs.astral.sh/uv/) to set up Python and the dependencies the first time (at home, with internet), then starts the server under `caffeinate` and opens `/tv` in the browser. After that first run, no internet is needed.
- **Running on a Batocera console:** the way the party uses it. `batocera/install.sh` puts the app in the console's menu (README).
- **Joining:** the TV shows a QR code with the server's local address (e.g. `http://192.168.1.23:8000`). The QR code is generated locally, no web service.
- **Wi-Fi:** assume the house Wi-Fi works. Backup: a phone's mobile hotspot that the server and the other devices join. Test on arrival that a phone can reach the server (some routers block that). The tablet alone can run the night if other phones can't connect.
- **Privacy:** the repo is public. Real names, scores, past winners, your own game list and photos all live in `data/`, which is gitignored. Examples and tests use made-up names.

### 7.1 Data model

SQLite, one file (`data/gamemaster.db`, gitignored). Schema changes go in numbered migration files. The first migration made tables for the October plan; most were never used, and a new migration reshapes them to this:

| Table | Holds | Lives |
|---|---|---|
| `person` | A friend's name | Across years |
| `game`, `game_format`, `game_version` | The game list (§5.2) | Across years |
| `party` | One night: theme, rounds planned, break length, status | Per party |
| `player` | A person at this party: phone token (hashed, if they have one), team, awake or out, redraw used | Per party |
| `team`, `draft_pick` | Teams and the order they were drafted | Per party |
| `hat` | Which games have been played this party | Per party |
| `round` | Number, group or challenges, status, when its break ends | Per party |
| `match` | A game in a round: game, format, wave, status | Per party |
| `match_side`, `match_player` | Sides and who's on each | Per party |
| `judge` | Who judges a match, and their vote. Never sent to a screen. | Per party |
| `result` | The winning side, or a tie | Per party |
| `event` | Every action. Feeds the TV's announcements and undo. | Per party |

## 8. Testing

- Unit tests for the draw (everyone placed exactly once, odd numbers, no game twice, formats and limits respected, waves balanced, rematches avoided), pools running out, late arrivals, redraws, judges (never in their own match, one vote each, votes never in a snapshot), scoring, undo and who makes the final.
- A **simulated party:** a script runs the TV, a tablet and a few phones through ten rounds with 18 players, adds latecomers and games, sends people to bed, refreshes screens, restarts the server mid-round, and checks the final scores.
- The browser tests already in `tools/` for the three games.
- A real run at home with the tablet and the TV before the next party.

## 9. Milestones

| # | What | Done when |
|---|---|---|
| **M0** | Lobby, joining, reconnecting. **Built.** | |
| **J** | Peril (§6), then Household Quarrel and Cabinet of Challenge. **Built.** | |
| **M1** | The night: both pools, teams, alternating rounds, waves, results, judges, breaks, scores, the final, on the TV, tablet and phones. | The simulated party runs clean, and a short real one with a few people works. |
| **M2** | The three built games join in: drawn from the hat, opened from the night's screen, back to it after, with their results counted. More challenges in the starter list, with timers and prompts. | A Quarrel win scores for the whole team without anyone typing it in. |
| **M3** | Polish: flag photos, sounds, titles, the look of the reveal. | It looks like a party, not a spreadsheet. |
| **M4** | Showcase: screenshots and a demo with simulated players. | Anyone can see it working without a party. |

## 10. Decisions

Settled 2026-12-28, after the party:
- **The hat comes first.** Short, silly contests were the best part of the night, and the hardest to get going by hand.
- **Rounds alternate** group game and challenges, with a break after each.
- **Challenges run in two waves,** so the other half can watch and judge.
- **Three judges, voting in secret.**
- **A tablet by the TV,** so the night doesn't depend on everyone's phone.
- **Teams are only for group games.** Challenges pair anyone with anyone.
- **One point per win, one redraw per person.**
- **Peril gets no more work for now.** Household Quarrel is more fun.
- **Dropped from the October plan:** energy and size slots for each round, everyone reporting their own match with disputes, star ratings.

Still standing from 2026-10-31:
- No single host; actions show on the TV and can be undone.
- Two teams by captains' draft in snake order. Flags are ceremony only.
- Games leave the hat once played.
- Going to bed keeps your points.
- A final between the top scorers decides the winner; the finalists pick the game.
- No hall of fame. Past champions are already on the trophy.
