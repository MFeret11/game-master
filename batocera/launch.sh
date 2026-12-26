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
QUIT_FILE=/tmp/gamemaster.quit
BROWSER_PROFILE="$GM_HOME/chromium"   # keeps the browser's settings between launches

# Which page each launcher opens, by its file name.
declare -A PAGES=(
  ["Game Master Peril.sh"]="/peril"
  ["Game Master Household Quarrel.sh"]="/survey"
  ["Game Master Cabinet of Challenge.sh"]="/roulette"
)
PAGE="${PAGES[$(basename "$0")]:-/peril}"

rm -f "$QUIT_FILE"

# Close the browser and server however this script ends: the menu's Quit, or
# Batocera's Hotkey + Start (which stops this script), the emergency exit.
# (flatpak kill can't find the browser in Batocera's setup, so match its processes.
# The [x] in each pattern keeps pkill from matching this script's own command line.)
cleanup() {
  pkill -f "[/]app/chromium/chrome" 2>/dev/null
  pkill -f "[b]wrap --args .* chromium" 2>/dev/null
  pkill -f "[p]ython -m gamemaster" 2>/dev/null   # also one left from an earlier launch
  rm -f "$QUIT_FILE"
}
trap 'cleanup; exit 0' TERM INT HUP

# A fresh server each launch (an old one may lack this launch's settings).
pkill -f "[p]ython -m gamemaster" 2>/dev/null
for _ in $(seq 1 10); do
  curl -s "http://127.0.0.1:$PORT/api/info" >/dev/null 2>&1 || break   # the old one is gone
  sleep 0.5
done
cd "$APP" || exit 1
# GM_GAMEPADS=1: the server reads the controllers (the browser in Flatpak can't).
# Cabinet of Challenge: the games come from a Batocera system with one folder per
# kind of game; gm-chain plays the pick and reopens this launcher afterward.
export GM_CHALLENGES="${GM_CHALLENGES:-/userdata/roms/challenges}"
export GM_CHAIN="$APP/batocera/gm-chain"
export GM_RETURN_ROM="$(readlink -f "$0")"
GM_PORT=$PORT GM_DATA="$APP/data" GM_QUIT_FILE="$QUIT_FILE" GM_GAMEPADS=1 "$PYTHON" -m gamemaster \
  >/userdata/system/logs/gamemaster.log 2>&1 &
for _ in $(seq 1 60); do
  curl -s "http://127.0.0.1:$PORT/api/info" >/dev/null 2>&1 && break
  sleep 0.5
done

# Full screen, no address bar, sounds allowed without a click first.
# --no-sandbox: Batocera runs everything as root, and Chromium refuses root otherwise.
# It only ever opens this app's own page on this machine.
flatpak run org.chromium.Chromium \
  --no-sandbox --kiosk --no-first-run --noerrdialogs --disable-infobars --disable-session-crashed-bubble \
  --autoplay-policy=no-user-gesture-required --ozone-platform-hint=auto \
  --user-data-dir="$BROWSER_PROFILE" "http://localhost:$PORT$PAGE" \
  >/dev/null 2>&1 &

# Wait for the browser to open, then for Quit (Start on any controller) or the browser closing.
browser_open() { pgrep -f "[/]app/chromium/chrome" >/dev/null; }
for _ in $(seq 1 30); do
  browser_open && break
  sleep 0.5
done
while browser_open && [ ! -f "$QUIT_FILE" ]; do
  sleep 0.5
done

cleanup
exit 0
