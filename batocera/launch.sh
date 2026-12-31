#!/bin/bash
# Game Master on a Batocera console: starts the server, opens the game full
# screen in Chromium, and closes both when someone picks Quit (or the
# browser exits). Copied into /userdata/roms/gmparty by install.sh, one
# copy per game; the file name picks the page (see PAGES below).
#
# Everything lives under /userdata, so Batocera updates keep it.

GM_HOME=/userdata/gamemaster
APP="$GM_HOME/app"
PYTHON="$GM_HOME/venv/bin/python"
PORT=8000
NAME=gamemaster.local                 # a short address for the phones, on any network (short_name.py)
QUIT_FILE=/tmp/gamemaster.quit
BROWSER_PROFILE="$GM_HOME/chromium"   # keeps the browser's settings between launches

# Which page each launcher opens, by its file name.
declare -A PAGES=(
  ["Game Master Shelf.sh"]="/shelf"
  ["Game Master Game Night.sh"]="/tv"
  ["Game Master Peril.sh"]="/peril"
  ["Game Master Household Quarrel.sh"]="/survey"
  ["Game Master Cabinet of Challenge.sh"]="/roulette"
)
PAGE="${PAGES[$(basename "$0")]:-/peril}"

LAUNCHER="$(readlink -f "$0")"
WAITING=/tmp/gamemaster.waiting   # names the launcher whose page waits behind a game (see hand-off below)

# Batocera waits until every copy of its output pipes is closed, and it hands this script
# spare ones. Close them, or the browser would hold up the menu after a hand-off.
for fd in /proc/$$/fd/*; do
  fd=${fd##*/}
  (( fd > 2 && fd != 255 )) && eval "exec $fd>&-"   # 255 is bash reading this file
done

# Close the browser and server however this script ends: the menu's Quit, or
# Batocera's Hotkey + Start (which stops this script), the emergency exit.
# (flatpak kill can't find the browser in Batocera's setup, so match its processes.
# The [x] in each pattern keeps pkill from matching this script's own command line.)
cleanup() {
  pkill -f "[/]app/chromium/chrome" 2>/dev/null
  pkill -f "[b]wrap --args .* chromium" 2>/dev/null
  pkill -f "[p]ython -m gamemaster" 2>/dev/null   # also one left from an earlier launch
  pkill -f "[a]vahi-publish-address -R $NAME" 2>/dev/null   # the server lets go of it, unless it was stopped hard
  rm -f "$QUIT_FILE" "$WAITING"
}
trap 'cleanup; exit 0' TERM INT HUP

serving() { curl -s -m 2 "http://127.0.0.1:$PORT/api/info" >/dev/null 2>&1; }
# Whether the server takes connections yet, answering or not (7 is curl's "refused").
door_open() { curl -s -m 0.2 "http://127.0.0.1:$PORT/api/info" >/dev/null 2>&1; [ $? -ne 7 ]; }
browser_open() { pgrep -f "[/]app/chromium/chrome" >/dev/null; }

start_all() {
  # A fresh server each launch (an old one may lack this launch's settings).
  cleanup
  for _ in $(seq 1 50); do
    serving || break   # the old one is gone
    sleep 0.1
  done
  cd "$APP" || exit 1
  # GM_GAMEPADS=1: the server reads the controllers (the browser in Flatpak can't).
  # Cabinet of Challenge: the games come from a Batocera system with one folder per
  # kind of game; gm-chain plays the pick and brings this launcher back afterward.
  export GM_CHALLENGES="${GM_CHALLENGES:-/userdata/roms/challenges}"
  export GM_CHAIN="$APP/batocera/gm-chain"
  export GM_RETURN_ROM="$LAUNCHER"
  # GM_MUSIC=1: the night turns the playlist down when it has something to say (music.py).
  GM_PORT=$PORT GM_DATA="$APP/data" GM_QUIT_FILE="$QUIT_FILE" GM_WAITING_FILE="$WAITING" GM_GAMEPADS=1 GM_MUSIC=1 GM_SHORT_NAME=$NAME "$PYTHON" -m gamemaster \
    >/userdata/system/logs/gamemaster.log 2>&1 </dev/null &

  # The party's playlist, behind the night. Only if Spotify is installed; it hides itself.
  if [ "$PAGE" = /tv ] && flatpak info com.spotify.Client >/dev/null 2>&1; then
    bash "$APP/batocera/Spotify.sh" >/dev/null 2>&1 </dev/null &
  fi

  # Open the browser as soon as the server takes connections, before it can answer: the first
  # page just waits for it (gamemaster/__main__.py). Starting side by side, the TV has a picture sooner.
  for _ in $(seq 1 300); do
    door_open && break
    sleep 0.1
  done

  # Full screen, no address bar, sounds allowed without a click first.
  # --no-sandbox: Batocera runs everything as root, and Chromium refuses root otherwise.
  # It only ever opens this app's own page on this machine.
  flatpak run org.chromium.Chromium \
    --no-sandbox --kiosk --no-first-run --noerrdialogs --disable-infobars --disable-session-crashed-bubble \
    --autoplay-policy=no-user-gesture-required --ozone-platform-hint=auto \
    --user-data-dir="$BROWSER_PROFILE" "http://localhost:$PORT$PAGE" \
    >/dev/null 2>&1 </dev/null &
  for _ in $(seq 1 150); do
    browser_open && break
    sleep 0.1
  done
}

if [ "$(cat "$WAITING" 2>/dev/null)" = "$LAUNCHER" ] && serving && browser_open; then
  # Back from a game: the page is already open, and gm-chain has put it on the TV.
  rm -f "$WAITING" "$QUIT_FILE"
  curl -s -m 2 -X POST "http://127.0.0.1:$PORT/api/roulette/back?here=true" >/dev/null
else
  start_all
fi

# Wait for Quit (Start on any controller), the browser closing, or a hand-off.
while browser_open && [ ! -f "$QUIT_FILE" ]; do
  sleep 0.1
done

# A hand-off: a game picked in the Cabinet is next (gamemaster/roulette/routes.py wrote this). Leave everything
# running behind it, so there's nothing to start again when the game ends.
if [ "$(cat "$QUIT_FILE" 2>/dev/null)" = "hand-off" ]; then
  echo "$LAUNCHER" > "$WAITING"
  rm -f "$QUIT_FILE"
  exit 0
fi

cleanup
exit 0
