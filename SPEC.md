# Game Master: Spec

Status: the shelf, Peril (§6), Household Quarrel and Cabinet of Challenge are built. The shelf was made after a party where the evening ran by hand, and hasn't run a real one yet.

## 1. The pitch

Game Master is an annual party: eight to twenty-some friends, a costume theme, and one winner who takes the trophy (and a dip in the ocean).

Left alone, a party plays the games everyone already knows, because nobody has to explain or organize them. The ones people talk about afterwards are the odd little contests: mental division, a pencil sharpened to the end, the best paper airplane. The app makes those as easy to start as flip cup. It draws the names and the games, and shows what each game needs. People do the rest.

## 2. Goals and non-goals

**Goals**
- The whole evening can be explained in three sentences (§3).
- A game takes no organizing: who plays, a one-line rule and what it needs are on the TV.
- **Guests play, the app keeps up.** One tablet by the TV, or a controller, is enough. Put it down after a draw and nothing goes wrong.
- People choose what gets played, and can add their own games, before or during the party.
- Nothing is lost if a screen refreshes, the Wi-Fi drops or the server restarts.

**Non-goals**
- Playing the contests on a screen. They happen in person. Peril, Household Quarrel and Cabinet of Challenge are the exceptions.
- Needing the score. Tapping in who won is optional, and a whiteboard works too.
- Accounts or cloud hosting.
- Drinking-game content. A group's own list can hold anything, but the starter list leans non-drinking.

## 3. The evening

**The first team to win four rounds takes the season. You get a point each time your team wins a round, and each time you win your own match. The top two from each team play off for the trophy.**

1. **Arrive.** Names go in on the tablet. People look through the games, pick what they'd like to play and add their own. Picked games are drawn first.
2. **Teams.** Find someone about as good as you: that's your rival, and the TV puts you on opposite teams. No rival? You're drawn at random, so the sizes come out as even as they can.
3. **The season,** best of seven rounds. Each one is drawn, and nobody has to take a game they don't want: swap it.
   - **Whole room:** one game, team against team.
   - **Split round:** everyone plays in small matches (1v1, 2v2, 3v3), always an odd number, against someone new. The team that wins more of them wins the round.
4. **The playoffs.** The two people with the most points on each team: each team's best plays the other's second, then the winners play for the trophy. Two from each, because by points alone the winning team nearly always takes all four spots. A tie for the last spot is one quick game. Before each match the TV draws three games to pick from.

Someone who comes late joins the smaller team. On uneven teams, someone plays twice, a different person each time.

## 4. Screens

| Screen | What it shows |
|---|---|
| **TV** (`/shelf`) | The games as boxes on a shelf, the draw, who plays whom, and the box that's open. Works on its own with a controller. |
| **Tablet** (`/`, or `/host`) | Everything the TV can do, plus names, teams, points and the games list. |
| **Phones** | Only for our own games: the judge's page (`/judge`) and the buzzers (`/buzz`). |

There's no single host: anyone can use the tablet, and Undo takes back the last step.

## 5. The shelf's rules

- A played game leaves the shelf. One nobody wants tonight can be left off it.
- A game says who can play it: the whole room, or 1v1, 2v2, 3v3. Some are kept for the playoffs: one-on-one, short, with a result anyone can see. If those run out, any 1v1 that needs no judge will do.
- A split round can be drawn without judged games, so every match runs at once.
- Household Quarrel and Peril open from their boxes and keep their own scores while they're played.
- The TV's show can always be skipped: the result is already decided.

## 6. Peril

Peril was built first (decided 2026-11-22), because trivia is the part of the night that's hard to do without an app. It works on its own, or opens from its box on the shelf.

### 6.1 Where the clues come from

- A public dataset of real quiz-show clues ([jwolle1/jeopardy_clue_dataset](https://github.com/jwolle1/jeopardy_clue_dataset), about 554,000 clues, 1984–2026). Every clue is an open question with a real category and dollar value, mostly cleaned of clues that need pictures or audio; the import drops the ones that slipped through, by their wording ("seen here").
- The app downloads the file the first time it's needed and keeps it in `data/` (gitignored). No clues are ever committed to the repo.
- Multiple-choice trivia sites (Open Trivia DB, The Trivia API) were tried and rejected: their questions are written for multiple choice, and the ones left after filtering were often ambiguous or obscure.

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
- **Running on the Mac:** `start.command` (double-click) uses [uv](https://docs.astral.sh/uv/) to set up Python and the dependencies the first time (at home, with internet), then starts the server under `caffeinate` and opens `/shelf` in the browser. After that first run, no internet is needed.
- **Running on a Batocera console:** the way the party uses it. `batocera/install.sh` puts the app in the console's menu (README).
- **Joining:** the TV shows a QR code with the server's local address (e.g. `http://192.168.1.23:8000/buzz`, a player's buzzer; the tablet uses `/`). The QR code is generated locally, no web service. For typing, the console also answers to `gamemaster.local` on whatever network it's on (`/judge`, `/buzz` for the game that's on, `/red` for a team); the codes keep the numbers, because some phones can't open `.local` names. Optional, off by default: players' phones come in over the internet, so cell data works too (README).
- **Wi-Fi:** assume the house Wi-Fi works. Backup: a phone's mobile hotspot that the server and the other devices join. Test on arrival that a phone can reach the server (some routers block that). The shelf needs no phones: the tablet, or just a controller, can run it.
- **Privacy:** the repo is public. Real names, scores, past winners, your own game list and photos all live in `data/`, which is gitignored. Examples and tests use made-up names.

### 7.1 Data model

SQLite, one file (`data/gamemaster.db`, gitignored). Schema changes go in numbered migration files.

| Table | Holds |
|---|---|
| `party`, `event` | The party in progress, and a log of every action |
| `shelf` | The evening as one JSON document: players, teams, the games that are out, and whatever was written down |
| `shelf_undo` | The copies Undo goes back to (the last 50) |
| `peril_*`, `survey_*` | Peril's and Household Quarrel's own games |

- **One document, not a table per thing.** An evening is small, belongs together and changes a few times a minute. Saving a whole new copy for every tap makes Undo one step for any action, with no code of its own.
- **Points are never stored.** They're added up from the rounds and matches every time.
- The games list is a YAML file (`games/shelf.yaml`, or your own `data/shelf.yaml`).
- The `night` tables are left over from Game Night, which the shelf replaced on 2026-12-31. Nothing reads them any more.

## 8. Testing

- Unit tests for the draw (every match a different game, picked ones first, nobody twice in a match, someone new each round), the teams, the points, Undo, the games file, and Peril and Household Quarrel.
- Browser tests in `tools/` that play whole games, with the TV, a tablet, phones and controllers.
- A real run on the TV before the next party.

## 9. Decisions

- **Simple enough to explain to a room that's had a few drinks** (2026-12-31). This replaced a longer format with head starts, qualifying matches and a bracket, and an app that ran the whole night by phone: rounds planned ahead, secret votes, awards and a timed break. Best of seven stayed, because everyone knows it already.
- **Rivals only make the teams.** In a split round you face someone new.
- **One point per win,** for a team's round or a match of your own, and it all adds up.
- **People choose the games.** Picking puts a game at the front of the draw.
- **A tablet by the TV,** so nothing depends on everyone's phone.
- **No hall of fame.** Past champions are already on the trophy.
