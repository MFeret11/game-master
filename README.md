# Game Master

Runs an annual party night from the TV. Pick your teams and the order of the night, then play group games and rounds of challenges: the TV draws who plays what, judges vote in secret, breaks end with the same song every time, and the best of each team meet in the final. One tablet by the TV runs the whole night, and anyone can join in from their phone by scanning a code. Two games of our own open right from it: *Peril!*, a quiz with real clues and buzzers, and *Household Quarrel*, a survey game.

The full plan is in [SPEC.md](SPEC.md).

| *Peril!* | *Household Quarrel* |
|---|---|
| ![The Peril board mid-game: six categories, three team scores, some clues already played](docs/screenshots/peril.png) | ![A Household Quarrel round: two answers up, one strike, Red playing](docs/screenshots/household-quarrel.png) |
| **Cabinet of Challenge** | **The phones** |
| ![The Cabinet of Challenge: an arcade cabinet with its three reels on 1 v 1, Sports and Football](docs/screenshots/cabinet-of-challenge.png) | ![A phone buzzer and the judge's card with the survey answers](docs/screenshots/phones.png) |

All the names in these pictures are made up.

![Game Night on the TV: a round of challenges, with who plays and who judges in each half](batocera/art/games/night-image.png)

## How it's built

- **One source of truth.** Every action is one SQLite transaction, then every screen (the TV, the tablet, the judge's phone, phone buzzers) gets a fresh snapshot. Screens ignore snapshots older than the one they show, so a slow network can't put an old state back.
- **The night is one document, and Undo is the copy before.** Each tap saves a new copy of the whole night, so taking a step back never needs its own code, and a restart in the middle of a draw picks up where it was. Scores are counted from the results every time, never stored.
- **A tap knows which step it was made on.** Two phones tapping at once, or one tapping twice, can't skip a step: the second tap is for a night that has moved on, and is refused.
- **Secrets stay on the server.** No vote, answer or hidden score is in what the screens get. The tablet asks for an answer separately, and only the one that's on the TV.
- **The draw decides first, then puts on a show.** The TV reveals a result the server already has, so skipping it, or reloading the page halfway, changes nothing.
- **One host page that says what to do.** In Peril and Household Quarrel, the judge's phone shows one instruction and one big button at every step, and Undo always steps back exactly one action. The page keeps the phone awake without https by playing a silent, blank video.
- **Phones as buzzers, over WebSockets.** The server decides who buzzed first and locks out the slower teams. A phone that locks, loses Wi-Fi or reloads the page rejoins its team on its own.
- **Game controllers read straight from Linux.** On the Batocera console the browser runs in a sandbox that hides controllers, so the server reads them from `/dev/input` with no extra libraries and passes the presses to the page.
- **No waiting around a game.** Cabinet of Challenge hands the TV to an emulator and is back 0.3 seconds after the game's window closes, down from 9 to 13. Its page stays open behind the game, already set for the next one, while the console's own menu works through its steps out of sight ([`batocera/gm-chain`](batocera/gm-chain)).
- **No build step.** The pages are plain HTML, CSS and JavaScript. TypeScript still checks them, from comments and a description of what the server sends ([`static/shared/types.d.ts`](static/shared/types.d.ts)), which the tests hold against the real server. The sounds are made in the browser with the Web Audio API, and all the artwork is drawn from code with free fonts, so there is no outside artwork to license.
- **Tested like a party.** 394 unit, API and WebSocket tests, including whole ten-round nights with latecomers, no-shows, undos and restarts, plus browser tests that play full games in headless Chromium with the TV, a tablet, phones and controllers.

## Running a night

**The shelf (new, and still being tried out):** open `/shelf` on the TV (on a console: **The Shelf** in the Game Master menu) and `/host` on a tablet next to it. Gamemaster picks the games and helps run them; people keep the score. Closest matches pair up as rivals and the TV splits each pair between Red and Blue. Then it draws: one game for the whole room, a split round (an odd number of 1v1s, 2v2s and 3v3s that uses everybody, called out match by match with rivals facing each other), or three for the finale to pick from. The game's box opens on the TV with the rule, the supplies and a timer. Swap any game the room doesn't want. Keeping score is optional: tap who won a round, or a match, and the TV shows it; skip it and nothing changes. Nobody needs a phone, and the TV works on its own with a controller.

The games are in `games/shelf.yaml`, or your own `data/shelf.yaml`, which the tablet's Games tab writes for you.

Open `/tv` on the TV (on a console: **Game Night** in the Game Master menu), and `/` on a tablet next to it. The tablet runs the night. Guests can scan the code on the TV for a page of their own (`/me`): type your name once, and your phone shows your team, what you play and judge, and when you're up. It can't change the night, only your own name and whether you skip a round or go home. Nobody needs a phone: the tablet and the TV have everything.

1. **Who's here.** Type names on the tablet or a phone: two people are enough, and twenty-some fit. Then plan the night, or leave it as it is: how many rounds, in what order (group games and challenges take turns, more of one than the other, or only challenges, and any single round can be changed), which kinds of match to allow (only 1v1, say, or no free-for-alls), and two to four teams, drafted by captains or dealt at random.
2. **Group games and challenges take turns,** with a break after each. Someone is called up to roll, and the TV draws.
   - A **group game** is team against team. Household Quarrel and Peril open from the tablet with the night's teams already in them, and their winner scores by itself. Games that need two sides work with three or four teams too.
   - **Challenges** are dealt a whole round at once, in two halves: half the room plays while the other half judges, then they trade places. So everyone knows from the start what they play and what they judge. The games are drawn first, and the room may veto one. Then the names, and the judges. If everyone in a match hates its game, they can re-roll it once.
3. **Who won?** Tap it. Judged games (a dance, a short story) get three judges, who each vote on their own phone or the tablet. The TV counts the votes as they come in, says "All votes are in", and then only who won. If there's an argument, **How the judges voted** under **Games** on the tablet has every vote of the night.
4. **Give it the TV** puts one match on the whole screen with what it needs: a division problem, a story title, a timer. Answers show only on the tablet.
5. **Someone's missing?** The TV draws a stand-in, who gets the point. Under **People**, anyone can skip a round or go home, and latecomers can be added any time.
6. **The break ends by itself** with the "come sit down" song (your own, if there's a `data/song.mp3`), and the next round starts with whoever is in the room.
7. **The awards,** handed out by the TV one by one: the longest winning streak, the longest dry spell, the busiest judge.
8. **The final:** the top scorer from each team, and anyone tied with them. The room picks the game, and the winner takes the trophy.

**No phone or tablet around?** Start on a controller opens a menu on the TV: carry on, undo, a new night, quit. Opened again with a night unfinished, the TV asks whether to carry on with it.

**Undo** at the bottom of the tablet takes back the last step, whatever it was, and says which.

On a console with the [Spotify](https://flathub.org/apps/com.spotify.Client) Flatpak installed, Game Night opens it in the background and turns the music down for the draws and the song. Log in once by scanning the code it shows (**Spotify** in the console's Ports menu).

## Playing Peril

One person is the **judge**: they host, and don't play. The TV shows the game, the judge runs it from their phone, and the teams buzz with their phones or game controllers.

1. Open `/peril` on the TV (start.command opens it for you). The judge and the teams can join in any order. The judge scans the gold code: that page (`/judge`) always says what to do next, with one big button for it, and a line to say to the room at most steps. The rules are on it too, ready to read out before the first clue. It follows the TV from game to game, so one scan lasts the night.
2. Players scan the green code and pick a team: their phone is the buzzer, and one per team is enough. Rather use a controller? Press **Start** on it and pick a team (left and right, then **A**). One that's only plugged in to charge stays out until someone presses Start on it, even mid-game. In Peril, once controllers have picked, only the teams someone has joined are in the game. The TV remembers the picks, so a controller that falls asleep comes back to its team. The judge picks the difficulty, swaps any category nobody would enjoy, renames teams (two to six) and taps **Start the game**.
3. The judge taps which team goes first; after that, the last team to get one right picks. They call a square and the judge taps it. The judge's phone shows the clue, without the answer, and the judge reads it out. **Open the buzzers** then puts the clue on the TV and the answer on the judge's phone: nobody can buzz before that. The teams have 25 seconds.
4. The first team in gets **one** answer, out loud, with a 25-second clock. **Right** gives them the value and puts the answer on the TV. **Wrong** takes it away and lets the other teams buzz to **steal**, one answer each.
   Two squares hide a **Double Trouble**: the team that picked it plays alone, no buzzers and no steal. The app knows whose turn it was; the judge just enters their wager ($5 up to their score, or $1,000 if that's more); then reads the clue out and starts their clock.
   A dud clue (it needs a picture, or makes no sense)? **Skip this clue**: the square closes for no points and the same team picks again.
5. **Slips are expected.** Buttons take one tap, but the ones that show the room an answer need a press and hold. **Undo** takes back the last thing the judge did, whatever it was, and says what that is; **Fix a score** (under **More**) puts an older mistake right. If a buzzer fails, the judge can tap the team that was first.
6. **Final Peril** after the last clue, or any time from **More** (parties run late): each team writes a wager on paper, the clue gets 30 seconds, then the judge enters one team at a time. It can be skipped: **End the game now**, also under **More**, goes straight to the winner. Double Troubles can be turned off in setup.

If the judge's phone drops off, the TV shows the code again and any phone can carry on from the same spot. To swap judges while one is on, press **X** or **Y** on a controller during setup, pick **Change judge** from the TV's menu mid-game, or tap **Let someone else host** under **More** on the judge's phone. A finished game shows it too. The page keeps the phone's screen on. **Start** on any controller opens the TV's own menu: new game, change teams, change judge, sound, quit. So an old game never needs a phone to clear; a new one started by mistake can be taken back from the judge's phone until play begins.

The clues are real quiz-show clues from a public dataset ([jwolle1/jeopardy_clue_dataset](https://github.com/jwolle1/jeopardy_clue_dataset)): regular episodes since 2015, full categories only, nothing that needs a picture or video (the few the dataset missed are dropped by their wording, so an odd one can still turn up). They're downloaded the first time (about 80 MB, kept as `data/clues.db`) and never committed. To get them ahead of time:

```sh
uv run python -m gamemaster.peril
```

Categories never repeat from one board to the next. Even the show's first round is hard for a party, so **Easier** draws from a hand-picked easy list, `data/peril-easy.yaml` (the format is in `gamemaster/peril/clues.py`); without that file it uses first-round categories. Categories full of dates before 1980 are only used once the others run out. To play only categories someone has read through, list their keys in `data/peril-approved.txt` (see `gamemaster/peril/clues.py`): boards draw from those first.

## Playing Household Quarrel

Open `/survey` (on a console: **Household Quarrel** in the Game Master menu).

The judge runs it from the same phone page as Peril, with every answer on it once the question has been read out (so none slips out by accident); that's also when the players see the question.

1. The judge names the two teams, picks 3 to 6 rounds and starts. Players join as in Peril: scan the green code, or press **Start** on a controller. After a two-team game of Peril, the names and controllers carry over (and the other way around), so Start alone puts a controller back on its team.
2. **Face-off:** one player from each team. The judge reads the question aloud, then taps **Show it on the TV**. First to buzz answers, even mid-question, and the judge presses and holds what they said (or **Not up there**). The #1 answer wins the face-off on the spot; otherwise the other player answers, and the higher answer wins. Both miss, and the next pair buzzes. The winner then plays the board or passes it.
3. That team guesses one at a time: right answers go up and into the bank, wrong ones are a **Strike**. After three, the other team gets one guess to steal the bank (the steal answer itself adds nothing).
4. The last round counts triple and the one before double, with questions worth at least 90 points. In a six-round game the last one counts quadruple, so a team that's behind can still win. Four rounds is the default. **Undo** takes back any step, and **Fix a score** is under **More**.
5. Tied at the end (or when the judge ends the game early, under **More**)? **Sudden death:** one more question at triple points, a face-off only, with just the #1 answer on the board. The first player to say it wins; anything else is **Not #1**, and the other player gets a go. Both miss, and the next pair buzzes.

The questions are real survey answers. `games/survey.yaml` holds 30 questions put to about 100 people each by the researchers behind the [ProtoQA dataset](https://github.com/iesl/protoqa-data) (CC BY 4.0). Add more in `data/survey.yaml` (never committed) and they're played alongside; check them with `uv run python -m gamemaster.survey check data/survey.yaml`. `tools/import_protoqa.py` turns ProtoQA's larger set of questions, which fans copied from TV-show surveys, into candidates to pick from for that file. Questions don't repeat until every one has been played.

## Playing Cabinet of Challenge

On a Batocera console: **Cabinet of Challenge** in the Game Master menu. Any controller drives it.

1. The machine is a slot machine with three reels and one arm. The left reel is the kind of challenge: **1 v 1**, **2 v 2** or a four-player **Free-for-all**, starting on the last one picked. **X** pulls the arm and that reel spins onto one at random (hold **A** to spin it faster); up and down look through it, and **A** picks the one in the bar instead. Only games that suit the kind go on the other reels: `formats` in `howto.yaml` lists them for each game (`[1v1, 2v2, ffa]`; a game without it suits all three).
2. The middle reel then fills with that kind's categories (in 2 v 2 and Free-for-all, small categories share a row), and the next pick or pull works on it. Each category is equally likely however many games it has. Where it stops, the right reel fills with that category's games and waits: look through it and pick one with **A**, or pull the arm with **X** for a random one.
3. Where the games reel stops is the game: its card takes the reel's place on the machine's screen, in its console's colors, with the year, the console's logo, the challenge, a screenshot and the box cover. **A** plays it now, **B** goes back to the reel. Each reel can be pulled again twice, and pulling the games reel again never stops on a game it already stopped on that round. Left and right move between the filled reels, **B** goes back a reel, and **Y** goes to the categories. A series (Mario Kart, say) lists its games to choose from. The card counts the controllers that are on and starts the game by itself after 10 seconds (20 for a series, to choose) once enough are on; **A** starts it right away.
   A series (every Mario Kart, say) is one row, so it's no likelier than any single game. When it wins, the card lists its games, oldest first, with one picked at random: up and down choose another, **X** picks one at random, **A** plays it.
   A game that has been played is crossed off and the reel won't stop on it again, in any format, though you can still pick it by hand. The categories reel skips a category once all its games are played, and won't stop on the last game's category twice in a row (kept in `data/played.json`).
   Holding **Select** for 5 seconds starts fresh: every played game comes back, for a new party night.
4. Quit the game with Hotkey + Start (the card calls Hotkey the center button) and the cabinet comes back for the next challenge. **B** twice on the left reel goes back to Batocera.

The games come from a Batocera system laid out as one folder per category, each holding ROMs or links to ROMs (a subfolder is a series), with names and box art from its `gamelist.xml`. `GM_CHALLENGES` points to it (default `/userdata/roms/challenges`); the cabinet shows an empty screen without one. To play the pick, the server hands off to [`batocera/gm-chain`](batocera/gm-chain), which asks the Batocera menu to start the game (its web API on port 1234). The cabinet stays open behind the game and is back on the TV the moment the game's window closes, ready for the next pick, even while an emulator is still shutting down behind it. If the game doesn't start, it isn't crossed off.

## Running it (Mac)

1. Get the folder onto the Mac (`git clone`, or download the ZIP).
2. Double-click **`start.command`**. The first run needs internet: it installs [uv](https://docs.astral.sh/uv/), Python and the libraries, and downloads the quiz-show clues. After that, no internet is needed.
3. The night opens in the browser. Mirror the screen to the TV and go full screen (⌃⌘F). For just a game, open `/peril` or `/survey` instead.
4. If macOS asks whether to allow incoming connections, say **Allow**, or phones can't join.
5. Phones on the same Wi-Fi scan the QR code.

The Mac stays awake while the window is open. Close the window to stop. Everything is saved as it happens, so starting again picks up where the party left off.

If macOS won't open `start.command` ("unidentified developer"), right-click it, choose **Open**, and confirm once.

**Wi-Fi:** some routers stop devices from reaching each other. If phones can't load the page, turn on a phone's hotspot and put the laptop and the other phones on it (SPEC §7).

## Running it on a Batocera console (controllers)

Game Master can also live on a [Batocera](https://batocera.org) retro console as its own **Game Master** system in the menu, played with game controllers instead of a keyboard and mouse.

```sh
# the first time, from this folder, on any computer that can reach the console over SSH:
tar --exclude=.git --exclude=data --exclude=.venv -cf - . | \
  ssh root@<console> 'mkdir -p /tmp/gm-src && tar -C /tmp/gm-src -xf - && bash /tmp/gm-src/batocera/install.sh'
```

The install script ([`batocera/install.sh`](batocera/install.sh)) copies the app to `/userdata/gamemaster`, makes a Python environment, downloads the clues, installs the Chromium Flatpak, and adds the system, the game and their artwork to the menu. Run it again to update; scores are kept.

After that, [`tools/update_console.py`](tools/update_console.py) does an update in one go: it turns the console on, checks that nobody is playing, backs up, installs, opens every game to see that it works, and turns the console off again. If anything fails, the old version goes back. The top of the file says where to put the console's address.

**If something goes wrong at the party**, `problems.log` in the data folder says which pages were opened, which phones connected and dropped, and any error on a page or in the server. A phone that isn't in it never reached the console: it's on another Wi-Fi, or using an old address. Read it with `tools/update_console.py --log`.

- **Phones first:** after the title screen, the TV shows a code for the players and one for the judge, who runs the game from their phone.
- **Controllers can buzz too:** press Start on one, pick a team (left/right, then A), and any face button buzzes. Start again opens the TV's menu: new game, change teams, change judge, sound, quit.
- **Anyone on a team's phone** can rename it.
- **Quitting:** Start on a controller, or Hotkey + Start as an emergency exit. Everything is saved, so relaunching picks up where you left off.

The browser on Batocera can't see controllers (Flatpak hides them), so the server reads them from Linux itself ([`gamemaster/gamepads.py`](gamemaster/gamepads.py), on with `GM_GAMEPADS=1`) and sends them to the page. Cabinet of Challenge's menu art is the cabinet itself, drawn at the TV's size by [`tools/cabinet_art.py`](tools/cabinet_art.py) from its own page. The other artwork and the title screen are drawn by [`tools/make_art.py`](tools/make_art.py) in the same look as the games' screens: a boardwalk at the shore on a December night, under a string of warm bulbs. Everything uses four free faces (SIL Open Font License): Shrikhand for the GAMEMASTER sign, Alfa Slab One for big numbers and the games' names, League Gothic for categories and answers, and Nunito Sans for everything else. These and the cabinet's fonts (Oswald, Cinzel) are all in [`static/fonts/`](static/fonts/), served by the app so no internet is needed. The winner's screen shows the party's trophy, drawn by [`tools/trophy_art.py`](tools/trophy_art.py) from the cabinet's drawing. The sounds and jingles are made by the browser, with no audio files ([`static/shared/sounds.js`](static/shared/sounds.js)): simple synth tones, softened by a filter and played through a short reverb so they sound like a TV studio rather than an old handheld.

## Your own games

The repo ships a generic starter list in [`games/starter.yaml`](games/starter.yaml), which also explains the format. Put your group's own list in `data/games.yaml`: it's used instead, from the next new night on, and is never committed. Check a file with:

```sh
uv run python -m gamemaster.night check data/games.yaml
```

## Development

```sh
uv sync                                   # install
GM_PORT=8765 uv run python -m gamemaster  # run (the night at /tv, its tablet at /, guests' phones at /me, Peril at /peril, buzzers at /buzz)
uv run pytest -n auto                     # unit + API + WebSocket tests, on every core
uv run ruff check .                       # mistakes and leftovers in the Python
uv run python tools/check_types.py        # type-checks the JavaScript (needs Node, not npm)
uv run python tools/smoke_night.py        # a short party: TV, tablet and phone in headless Chromium
uv run python tools/check_tv_fits.py      # nothing cut off on the TV, with the longest names and rules
uv run python tools/check_names_fit.py    # the same with 64-letter team names, in every game and on the phones
uv run python tools/smoke_gamepad.py      # three controllers (add --server-pads for the console's way)
uv run python tools/smoke_internet.py     # a phone through the front door, with a stand-in for the internet
uv run python tools/smoke_votes.py        # judges voting on their phones, and the TV announcing the winner
uv run python tools/smoke_menu.py         # the night's menu on the TV, with only a controller
uv run python tools/smoke_survey.py       # a whole Household Quarrel game: TV, judge's card, phone buzzer
uv run python tools/smoke_cabinet.py      # Cabinet of Challenge: reels, cards, starting a game (also takes --server-pads)
uv run python tools/play_all.py           # all of these browser games at once (add --on-pc to use a faster computer)
uv run python tools/render_sounds.py out/ # the jingles and sounds as WAV files, to listen to
uv run --with pillow --with numpy python tools/make_art.py   # the title screens and the other menu art
uv run --with pillow python tools/cabinet_art.py   # Cabinet of Challenge's menu art
uv run --with pillow python tools/night_art.py    # Game Night's menu art
```

GitHub runs all of these checks on every push, the browser games included.

### Where things are

The server (`gamemaster/`) and the pages (`static/`) have the same folders: one per game, plus what they share. Each folder's main file starts with a list of what the others do.

| | Server | Pages | Called in the code |
|---|---|---|---|
| Game Night | `gamemaster/night/` | `static/night/` (`tv.js`, `remote.js` for the tablet and `me.js` for guests' phones) | `night` |
| Peril | `gamemaster/peril/` | `static/peril/` | `peril` |
| Household Quarrel | `gamemaster/survey/` | `static/survey/` | `survey`, its first name |
| Cabinet of Challenge | `gamemaster/roulette/` | `static/roulette/` | `roulette`, its first name |

- **`gamemaster/`** itself: `app.py` puts the web server together, `server.py` holds what every part shares, `live.py` is the WebSocket, `pages.py` gets a page ready to send, `problems.py` keeps the problem log. Each game's web addresses are in its `routes.py`.
- **`static/gameshow/`** is what Peril and Household Quarrel have in common on the TV: the title screen, scores, takeovers, controllers, codes to scan. **`static/judge/`** and **`static/buzz/`** are the phones that go with them.
- **`static/shared/`** is for every page: the connection, sending a tap (`post.js`), sounds, controllers, colors and fonts (`base.css`).
- **`batocera/`** is the console's side, and **`tools/`** has the browser tests and the scripts that draw the art, and update the console.

How a tap travels: the page posts an action to `/api/<game>`, `routes.py` looks it up, a function changes the game in one transaction, and the server sends every screen the new state, which the game's `view.py` put together. The screens draw it.

- **Server:** Python, FastAPI, WebSockets. The SQLite database (`data/gamemaster.db`) is the source of truth. Every action is one transaction, then every screen gets a fresh snapshot.
- **Pages:** plain HTML, CSS and JavaScript in `static/`. No build step. The fonts are in `static/fonts`, and nothing is loaded from the internet.
- **Settings (environment):** `GM_PORT` (default 8000), `GM_SHORT_NAME` for a short address too (`gamemaster.local/judge`, `/buzz`, `/red`; the console sets it, and it needs avahi and port 80), `GM_DATA` (default `./data`), `GM_PUBLIC_URL` to override the address in the QR code, `GM_INTERNET=1` to let guests' phones in over the internet (off by default, see below).
- **Phones over the internet (off by default):** like Jackbox, so a phone on cell data or another Wi-Fi works too. With `GM_INTERNET=1` and [cloudflared](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) installed (or its path in `GM_CLOUDFLARED`), the server opens an outgoing connection to Cloudflare and the guests' codes on the TV switch to its address. They switch back to the home address whenever it stops working. Those phones need the key in the code, and reach only the guests' page and the buzzers: [`gamemaster/front_door.py`](gamemaster/front_door.py) lists what's open and refuses the rest. The tablet and the judge's phone stay on the home Wi-Fi.

## Privacy

Everything about a real party (names, scores, your own game list, the problem log with the phones' addresses) and the downloaded quiz-show clues live in `data/`, which is gitignored. Examples and tests use made-up names.

## License

MIT
