# Game Master — Spec

Status: built so far are the TV lobby and joining (M0, 2026-10-31), Peril (§6), Household Quarrel and Cabinet of Challenge. The night itself (teams, hat, rounds, scores) was replanned and built on 2026-12-28, after a party where it ran by hand. It has not run a real party yet.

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
2. **Fill the pools.** Guests type their names on the tablet or their own phone, and anyone can add someone else. The game pool is already loaded (§5.2). Two people are enough for a night.
3. **The plan and the teams.** How many rounds, in what order, which kinds of match (§5.4), and two to four teams, by a captains' draft or at random (§5.3). It's all filled in already, so a group in a hurry only taps on. Then the teams are made, then come the flags and the flag ceremony. Teams are only for the group games.
4. **Rounds.** Ten by default, alternating unless the plan says otherwise (§5.4):
   - **Group game:** the whole room, team against team. The TV says *"Round 1: Flip Cup"*.
   - **Break:** a 10-minute countdown.
   - **Challenges:** everyone gets one small contest, in two halves. While one half plays, the other judges.
   - **Break,** and around again.
5. **The final.** The best of each team play one last game for the trophy (§5.8).
6. **The end.** The TV crowns the Game Master. Trophy, ocean.

## 4. Roles and screens

| Screen | Where | What it shows |
|---|---|---|
| **TV** (`/tv`) | Full screen on the TV | The round: who plays what, what's still going, scores, rounds left, the break countdown. Display only. |
| **Tablet** | By the TV | Add a name, tap who won, vote as a judge. Goes back to its first screen after each use, ready for the next person. |
| **Phone** (`/`) | Anyone who wants one | The same as the tablet, for one player: your next match, "who won?", your judge's vote. Also the scoreboard, for when a game has the TV. |
| **Party controls** | Tablet and phones, one tap away | Next round, breaks, vetoes, re-rolls, teams, add games, fix a result. |

There's no single host: anyone can use the party controls. The TV announces what was done, and every action can be undone.

Peril and Household Quarrel keep their judge, who runs the game from a phone (§6.3).

## 5. Features

### 5.1 Joining and reconnecting

The hard requirement: **refreshing never breaks anything.**

- There's nothing to sign in to. Every device that opens the page gets the same buttons, and a name is only a name in the list. (The first version gave each phone its own player, with a token; one tablet for everyone made that pointless.)
- The server holds everything. A page that opens, reloads or reconnects gets the whole night and draws it.
- Pages reconnect by themselves, at once when a phone wakes up. Meanwhile they say "Reconnecting…".
- **A tap carries the step of the night it was made on.** If the night has moved on since, it's refused, so a double tap or two people at once can't skip a step.
- The TV can be reloaded any time, also in the middle of a draw: the result was decided before the show began.
- **Restart:** every tap is saved before anyone sees it. The night, scores and breaks come back.

### 5.2 The pools

**Players.** Anyone in the pool and awake is drawn. A guest who arrives late is added the same way and plays from the next round.

**Games.** Each game has:
- a name and a one-sentence description;
- **group or challenge:** the whole room, or a small contest;
- for a challenge, **the formats it allows:** 1v1, 2v2, 3v3, 2v2v2 or free-for-all, with a smallest and largest number of players;
- **how it's decided:** played out (somebody clearly wins) or judged (§5.6);
- optionally, **what the TV should run for it:** a timer, a writing clock, or a prompt drawn from a list (a story title, a division problem);
- optionally, when it suits (early or late), a place, and a bag number (§5.10);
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

**The mix.** Mostly partners and small teams, not duels: 2v2, 3v3 and 2v2v2, with at most one 1v1 and one free-for-all in each half of a round. A group can leave kinds out in the plan, and play only 1v1s, for example. If the number of people doesn't work out for what's left, one match is of another kind: with 17 people and only 1v1s, one match has three. More people play together, there are fewer matches to follow at once, and fewer games are used: about five a round with 18 players, so about 25 for five rounds. The starter list needs to grow to match.

The list is a plain file (`data/games.yaml`), and games can be added from the party controls mid-party. The repo ships a generic starter list. A group's own list lives in `data/`, which isn't committed.

### 5.3 Teams

Two, three or four teams, chosen at the start. The party has always had two; three suits a bigger crowd.

Household Quarrel and a few others need exactly two sides. With four teams, they pair up for that game; with three, the room splits into two mixed sides. Points belong to people, so either way everyone on the winning side gets one.

**Teams are only for the group games.** Challenges ignore them: teammates can be drawn against each other.

**At random,** the TV deals everyone onto a team, one name at a time. Or with captains:

1. **Captains:** tap one name per team, or let the TV draw them.
2. **Coin flip** on the TV for who picks first.
3. **Snake draft:** A, B, B, A, A, B… The captain calls a name and anyone taps it. **Undo** takes back a pick.
4. **Names and colors.** Each captain names their team and picks a color. Peril and Household Quarrel use the same names.
5. **Flags.** Teams make them by hand while the TV counts down, then present them to the room as the TV announces each team. Ceremony only, no points. A photo of the flag can be the team's banner on the TV.

**Late arrivals** go to the smaller team. Anyone can be moved between teams; points belong to people, so a move changes nobody's score.

### 5.4 Rounds

- **The plan** is made before the teams, on one page of the tablet, and the TV shows it as a row of tiles:
  - how many rounds: ten by default, two to twenty. Rounds can be added or dropped during the night, too;
  - their order: group games and challenges take turns (the default), two rounds of challenges for every group game, two group games for every round of challenges, or only challenges. Tapping one round changes just that one;
  - which kinds of match can come up (§5.2).
- At least one round has to be challenges: everyone on a team gets the same points from group games, so without them the whole room would be in the final.
- The order is known from the start so people learn it. What's random is the game and the opponent.
- **Next round** draws it. The TV reveals the draw, then shows the round until it's done.

**A group round** draws one game from the group pool. A game can be the opener (flip cup, for the first group game), or picked by hand instead of drawn.

**A challenge round** gives every awake player exactly one match to play, and one to judge:
1. The app draws games until there's a place for everyone, then fills the places with players at random. Any two people can meet; it avoids pairs who already have.
2. Every game drawn is different. With an odd number of players, one match is a free-for-all of three or five.
3. The round has **two halves** of about the same number of players. The first half plays while the second judges, then they trade places. Everyone who isn't playing judges something (§5.6). Fewer than four people play all at once, without judges.
4. Limits: two judged matches per half, so there are enough judges, and one Cabinet of Challenge match per round, because it takes over the TV. Phones and the tablet still show the round meanwhile.

**The reveal.** The draw is a show, not a list. It's built with the first version, not added as polish later.
- The app calls a random player up to press **Roll** on the tablet.
- **Challenges, games first.** The whole round's games land one by one, both halves side by side, each on its own card with empty places: *"Dance contest: ___ vs ___"*. Nobody knows yet who is playing what.
- **Veto.** Before any names come up, the room can throw a game out: one veto per round, tapped on the tablet. Another game spins into its card.
- **Then the players.** Names tumble and drop into the first place on each card, one card at a time. A second pass brings the opponents, so for a while everyone is waiting to see who they've got. A drumroll builds, and each landing has its own sound.
- **Then the judges,** a card at a time. Now everyone knows their whole round: you're judging mental division, and then you have a few minutes to write a short story. (The second half used to stay secret until the first was done. Knowing is more fun.)
- **Group games** get one longer spin.
- A tap skips to the result, for late in the night.

**Re-rolls.** Once the names are up, if nobody in a match wants its game, they can re-roll it: everyone in the match has to agree, and one of them taps **Re-roll**. The game spins again on the TV with the same players, and the refused game goes back in the pool. Each match gets one re-roll, before it starts, and the second game stands. One person alone can't get out of a dance contest.

**The TV during challenges** (made-up names):

```
 ROUND 4 of 10 · First half · 1 of 3 done                              3:12
 FIRST HALF                                    THEN YOU TRADE PLACES
   Paper airplane      Sam vs Jordan             Mental division   Riley vs Drew
     judge: Riley        (Jordan won)              judges: Sam, Jordan
   Short story         Alex vs Casey             Limbo   Quinn, Avery, Jamie
     judges: Drew, Quinn, Avery                    judges: Alex, Casey, Morgan
```

Names are in their team's color. The scores are up during group games and breaks, not here.

**The spotlight.** One match can have the whole TV: its game, its players, and what it needs. That's a division problem, a story title, a topic for a rap, or a big timer. Anything the players shouldn't see (the answer, a word to act out) shows only on the tablet.

**The board is read from across the room.** The half that's playing gets most of the screen, and the fewer matches there are, the bigger each one is drawn.

**The night can change length.** Rounds can be added or cut during any break. Hidden scores and late-night games follow the new last round.

**Breaks.** Once the last result is in, a 10-minute countdown starts on the TV, with the scores. The song at the end calls everyone back (§5.10). **5 more minutes** and **Start now** change it. One slow match doesn't hold up the room: anyone can start the break, and that match can still be reported later.

**How long it takes.** A group game of about 20 minutes, challenges of about 25 and two breaks make 65 minutes, so ten rounds take about five and a half hours.

### 5.5 Reporting who won

- When a match is over, someone taps the winner: a player in it, or anyone else, on the tablet or a phone. One tap settles it. **Tie** is there where it makes sense.
- The TV announces it, in a band across the bottom of the screen, whatever else is up. A wrong tap can be undone or changed, any time.
- A free-for-all has one winner.
- Peril and Household Quarrel report their own result.
- A match can be cancelled if it can't be played; its players get another draw.

### 5.6 Judged games

1. Everyone in the half that isn't playing judges one match. A judged game gets **three judges** first, from whoever has voted least; then every other match gets someone, to keep an eye on it and say who won; then the rest spread out. A judged game never gets an even number of judges, or more than five. The TV shows all their names. With fewer than three, its judges and the room decide and someone taps the winner. A judge who doesn't show up is replaced like a player (§5.10), or dropped.
2. The players make their entry, then perform it as soon as it's ready. Judges and anyone else gather for it.
3. Each judge votes on their own phone, or on the tablet: tap your name, tap the winner. The tablet then clears for the next judge. The name only makes sure nobody votes twice.
4. **Votes are secret.** The TV shows how many have voted. Once all are in it says so, and a moment later it announces the winner only, never the count: a 3–0 would give everyone's vote away. No screen shows who voted for whom, but it's kept: the tablet can look it up, after asking, to settle an argument.
5. If the votes are tied, which takes a free-for-all, the room decides.

### 5.7 Scoring

- **One point per win.** In a group game everyone on the winning team gets it; in a 2v2 both winners do. A tie gives nobody a point.
- Everyone is drawn every round, so everyone who stays in has the same number of chances.
- Scores are added up from the results each time, so fixing one result fixes everything.

### 5.8 The final

- **The reveal:** scores are hidden for the last two rounds, then the TV brings the finalists up one at a time.
- **Who's in:** the top scorer from each team, plus anyone on their team tied with them. Everyone on a team gets the same points from group games, so the best of each team is whoever won the most challenges. (Taking the highest scores overall let the team that won more group games fill the final: it happened at the 2026 party, and in about two thirds of simulated nights.)
- **The game:** the room picks it, out loud, and someone taps it. It isn't random. The TV can show the games that suit the number of finalists, played or not, to choose from. **Draw for us** is there if the room would rather leave it to fate.
- **Winner takes all.** The winner of the final is the Game Master, whatever the points say. A tie means another game between those tied.

**The awards** come first, after the last break. The TV hands them out one by one: team of the night, longest dry spell, longest winning streak, busiest judge, and who stood in most. They're counted from what happened, nobody votes. None of them says who scored most, so they don't give the finalists away. One that more than three people would share is left out. (The idea is from [Spielwiese](https://github.com/maytheforcebewithy/spielwiese).)

### 5.9 Sitting out and going to bed

- **Skip this round,** one tap by the player or anyone else, no questions asked. They're back in the draw for the next round by themselves.
- **I'm out,** tapped by the player or anyone else, takes them out of the draw. They keep their points, and one tap brings them back for the next round.
- If a team gets thin, move people across (§5.3).

### 5.10 Keeping the party together

Assume a loud room where nobody reads much, remembers rules or comes when called.

- **One song means "come back".** It plays at the end of every break, always the same one, and the round is rolled when it ends. A group can use its own (a file in `data/`); otherwise it's a built-in jingle.
- **The party's playlist runs through the same box.** The official Spotify app runs on the console, behind the game's screen, and is controlled from the phone of whoever's account it's on. (Open-source Spotify Connect players don't work anymore: Spotify refuses them the songs.) The app fades it down for the song and the reveals, then back up. Ideally it plays on the TV's soundbar and a Bluetooth speaker at once. To be tested: Bluetooth lags, so the soundbar has to be delayed to match.
- **The night never waits for everyone.** The roll happens on time and missing players are drawn anyway: their friends go and find them. If someone still doesn't show, one tap has the TV draw a stand-in from whoever's free, who gets the point if they win. Someone who was just missing isn't drawn again in that half, to play or to judge. The stand-in is whichever judge can best be spared.
- **Captains round up their teams.** The TV asks them to when the song starts.
- **Every challenge is one sentence and about five minutes.** The TV shows a big clock. When it runs out, the TV asks who won, and the night moves on either way.
- **Few words, big type.** One thing at a time on the TV, and big buttons on the tablet with nothing to type once the names are in.
- **It gets simpler as it gets later.** A game can be marked **early** (writing, mental math, anything with running, climbing or something sharp) or **late** (silly and easy). Early games stop being drawn for the last third of the night, and late ones wait until then. Unmarked games can come up any time.
- **Bags (optional).** The supplies for a challenge, packed in a numbered bag before the party. If a game has a bag number or a place, the TV says so: *"Sam vs Jordan, bag 4, kitchen table"*.

### 5.11 Later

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
- The judge opens a square: the TV shows its category and amount, and the judge reads the clue out from the phone, without seeing the response. Opening the buzzers puts the clue on the TV, shows the judge the response, and starts 25 seconds (decided 2026-12-29: the room listens first, and the judge can't let the answer slip).
- **Buzzers:** the first team in locks the others out; the server refuses early and late buzzes. Ways to buzz:
  - a phone buzzer page (`/buzz`), the main way: pick your team, one big button (decided 2026-12-28, after a party played on phones: the page now keeps the screen on, which was why controllers used to come first);
  - a game controller (any face button), for anyone who'd rather: press Start on it to join;
  - keys `1`–`6` on the TV's computer (by team number), for arcade buttons that type a key;
  - the judge taps the team that was first, any time, if a buzzer fails.
- The team that buzzed gives **one** answer out loud, with a 25-second clock on screen (shown only; the judge decides). **Right** (+value) puts the response on the TV. **Wrong** (−value) opens a **steal**: the other teams get a fresh 25 seconds, one answer each. Once every team has missed, or the judge says nobody knows, the response goes up.
- **Mistakes:** the judge is performing, so slips are expected. Buttons take one tap, in both games, except the ones that show the room an answer, which Undo can't take back: those are pressed and held for half a second (since 2026-12-29); a tap right after a step doesn't count; **Undo** steps back exactly one thing, on any step, and says what it will be, even a new game started by accident; **Fix a score** adds or takes away points by hand.
- **Double Troubles:** two per board, in different columns, never in the top row and more often in the lower ones; hidden from every screen until picked. The team whose turn it was plays it (the judge says who goes first, then the last team to get one right picks; either can be changed), and the judge enters its wager: $5 up to the team's score, or up to $1,000 if that's more. The judge reads the clue out and starts that team's clock, which puts it on the TV. There are no buzzers and no steal, and right or wrong is worth the wager.
- **Final Peril** (from the same dataset): each team writes a wager and an answer on paper; the judge enters both after the reveal, one team at a time.

## 7. Tech

- **Server:** Python 3, FastAPI, Uvicorn, WebSockets. One process. The database (§7.1) is the source of truth: every action is one transaction, then the new state goes out to the screens.
- **Pages:** plain HTML, CSS and JavaScript. No build step, no framework.
- **One state, many views:** every change goes through the server, which bumps a version number and sends the new state (or a small update) to every screen. A screen that misses updates simply asks for a full snapshot.
- **Running on the Mac:** `start.command` (double-click) uses [uv](https://docs.astral.sh/uv/) to set up Python and the dependencies the first time (at home, with internet), then starts the server under `caffeinate` and opens `/tv` in the browser. After that first run, no internet is needed.
- **Running on a Batocera console:** the way the party uses it. `batocera/install.sh` puts the app in the console's menu (README).
- **Joining:** the TV shows a QR code with the server's local address (e.g. `http://192.168.1.23:8000/me`, a guest's own page; the tablet uses `/`). The QR code is generated locally, no web service. For typing, the console also answers to `gamemaster.local` on whatever network it's on (`/judge`, `/buzz` for the game that's on, `/red` for a team); the codes keep the numbers, because some phones can't open `.local` names. Optional, off by default: guests' phones come in over the internet, so cell data works too (README).
- **Wi-Fi:** assume the house Wi-Fi works. Backup: a phone's mobile hotspot that the server and the other devices join. Test on arrival that a phone can reach the server (some routers block that). The tablet alone can run the night if other phones can't connect.
- **Privacy:** the repo is public. Real names, scores, past winners, your own game list and photos all live in `data/`, which is gitignored. Examples and tests use made-up names.

### 7.1 Data model

SQLite, one file (`data/gamemaster.db`, gitignored). Schema changes go in numbered migration files.

| Table | Holds |
|---|---|
| `party`, `event` | The party in progress, and a log of every action |
| `night` | A night as one JSON document: players, teams, both pools, the round, its matches and votes, and every result |
| `night_undo` | The copies Undo goes back to (the last 50) |
| `peril_*`, `survey_*` | Peril's and Household Quarrel's own games |

- **One document, not a table per thing.** A night is small, belongs together and changes a few times a minute. Saving a whole new copy for every tap makes Undo one step for any action, with no code of its own.
- **Scores are never stored.** They're added up from the results every time.
- **What a screen gets is not the document** (`night.view`): votes, answers and hidden scores are left out on the server.
- The games list is a YAML file (§5.2), read when a new night starts. Games added during a party stay with that night.

## 8. Testing

- Unit tests for the draw (everyone placed exactly once, odd numbers, no game twice, formats and limits respected, halves balanced, everyone judging, rematches avoided), pools running out, late arrivals, skipped rounds, stand-ins, early and late games, vetoes (one per wave), re-rolls (once per match, same players), the second wave staying hidden until its turn, judges (never in their own match, one vote each, votes never in a snapshot), scoring, undo and who makes the final.
- A **simulated party:** a script runs the TV, a tablet and a few phones through ten rounds with 18 players, adds latecomers and games, sends people to bed, refreshes screens, restarts the server mid-round, and checks the final scores.
- Browser tests in `tools/` for the night and each of the three games.
- A real run at home with the tablet and the TV before the next party.

## 9. Milestones

| # | What | Done when |
|---|---|---|
| **M0** | Lobby, joining, reconnecting. **Built.** | |
| **J** | Peril (§6), then Household Quarrel and Cabinet of Challenge. **Built.** | |
| **M1** | **Built 2026-12-28.** The night: both pools, teams, alternating rounds, the reveal, results, judges, breaks with the song, scores, the final, on the TV, tablet and phones. | The simulated party runs clean, and a short real one with a few people works. |
| **M2** | **Built 2026-12-28,** except for a longer list of challenges. The three built games join in: drawn from the hat, opened from the night's screen, back to it after, with their results counted. More challenges in the starter list, with timers and prompts. | A Quarrel win scores for the whole team without anyone typing it in. |
| **M3** | Polish: flag photos, more sounds, titles. | It looks like a party, not a spreadsheet. |
| **M4** | Showcase: screenshots and a demo with simulated players. | Anyone can see it working without a party. |

## 10. Decisions

Settled 2026-12-29:
- **The night is planned at the start:** how teams are picked (captains or at random), the number and order of the rounds, and which kinds of match can come up.
- **A challenge round is dealt all at once,** both halves, and everyone who isn't playing judges. Replaces one wave at a time.
- **Two people are enough.**

Settled 2026-12-28, after the party:
- **The hat comes first.** Short, silly contests were the best part of the night, and the hardest to get going by hand.
- **Rounds alternate** group game and challenges, with a break after each. (Now the default order.)
- **Three judges, voting in secret.**
- **A tablet by the TV,** so the night doesn't depend on everyone's phone.
- **Teams are only for group games.** Challenges pair anyone with anyone.
- **One point per win.**
- **The draw is a show:** the games first, a chance to veto one, then the players.
- **A re-roll needs everyone in the match to agree,** once per match.
- **The night runs on time without everyone:** one song calls people back, nobody is waited for, and anyone can skip a round.
- **The top scorer from each team makes the final,** so it's never all one team.
- **The room picks the final's game.** Drawing it is only an option.
- **Peril gets no more work for now.** Household Quarrel is more fun.
- **Dropped from the October plan:** energy and size slots for each round, everyone reporting their own match with disputes, star ratings.

Still standing from 2026-10-31:
- No single host; actions show on the TV and can be undone.
- Teams by captains' draft in snake order. Flags are ceremony only.
- Games leave the hat once played.
- Going to bed keeps your points, and your place in the final if they're enough.
- A final decides the winner.
- No hall of fame. Past champions are already on the trophy.
