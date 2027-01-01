#!/bin/bash
# Updates Game Master on the console, and checks that the new version works there. If it
# doesn't, the old one goes back. Run from a copy of this repo by tools/update_console.py:
#   bash batocera/update.sh [--screens]
# --screens: also open every game on the TV, as the menu does. Only when nobody is watching it.
#
# The party's scores and crossed-off games come out as they went in, whatever the checks did.
set -euo pipefail

GM_HOME=/userdata/gamemaster
APP="$GM_HOME/app"
ROMS=/userdata/roms/gmparty
BACKUPS=/userdata/system/backups
KEEP=3                    # this script's own backups: the newest ones stay
CHECK_PORT=8099           # a spare one, for looking at the pages without the TV
PAGES=(/shelf /host / /judge /buzz /peril /survey /roulette)
OPEN_SECONDS=30           # for a game's page to be up on the TV
MENU=http://127.0.0.1:1234
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/var/run}" WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-wayland-0}"

say() { echo "  $*"; }
game_master_on() { pgrep -f "[p]ython -m gamemaster" >/dev/null; }
playing() { game_master_on || pgrep -f "^/usr/bin/python /usr/bin/batocera-launch" >/dev/null; }

not_playing() { ! playing; }

wait_for() {   # wait_for SECONDS COMMAND...
  local end=$(( SECONDS + $1 )); shift
  until "$@"; do (( SECONDS < end )) || return 1; sleep 0.3; done
}

# Before -----------------------------------------------------------------------------------

if playing; then
  say "Somebody is playing. Nothing was changed."
  exit 1
fi
[ -d "$APP/data" ] || { say "Game Master isn't on this console yet: run batocera/install.sh."; exit 1; }

BACKUP="$BACKUPS/gamemaster-update-$(date +%F-%H%M%S).tar.gz"
mkdir -p "$BACKUPS"
tar -C /userdata --exclude=__pycache__ -czf "$BACKUP" gamemaster/app roms/gmparty
tar -tzf "$BACKUP" >/dev/null
say "Backed up to $BACKUP"

put_back() {   # put_back FOLDER, as it is in the backup
  rm -rf "/userdata/${1:?}"
  tar -C /userdata -xzf "$BACKUP" "$1"
}

finish() {
  local result=$?
  # Nothing may still be using the files.
  curl -s -m 2 -X POST http://127.0.0.1:8000/api/quit >/dev/null || true
  wait_for 5 not_playing || pkill -f "[p]ython -m gamemaster" || true
  [ -z "${CHECKING:-}" ] || rm -rf "$CHECKING"
  if (( result )); then
    say "Something went wrong: the old version goes back."
    put_back gamemaster/app
    put_back roms/gmparty
    curl -s -m 5 "$MENU/reloadgames" >/dev/null || true
  else
    put_back gamemaster/app/data
  fi
}
trap finish EXIT

# The new version ----------------------------------------------------------------------------

bash "$(dirname "$0")/install.sh" >/tmp/gm-install.log 2>&1 || { tail -20 /tmp/gm-install.log; exit 1; }
say "Installed"

# Every page answers, with a copy of the party's own data -------------------------------------

CHECKING=$(mktemp -d)
cp -a "$APP/data/." "$CHECKING/"
(cd "$APP" && GM_PORT=$CHECK_PORT GM_DATA="$CHECKING" exec "$GM_HOME/venv/bin/python" -m gamemaster) >"$CHECKING/server.log" 2>&1 &
SERVER=$!
answers() { curl -sf -m 5 -o /dev/null "http://127.0.0.1:$CHECK_PORT$1"; }
if ! wait_for 20 answers /api/info; then
  say "The server didn't start:"; tail -15 "$CHECKING/server.log"; exit 1
fi
for page in "${PAGES[@]}"; do
  answers "$page" || { say "$page doesn't open."; tail -15 "$CHECKING/server.log" "$CHECKING/problems.log"; exit 1; }
done
kill "$SERVER"; wait "$SERVER" 2>/dev/null || true
say "All ${#PAGES[@]} pages answer"

# Every game opens on the TV --------------------------------------------------------------------

menu_up() { wlrctl toplevel list 2>/dev/null | grep -q emulationstation && curl -s -m 2 -o /dev/null "$MENU"; }

# With the TV off there's no screen, and the menu can't open anything: give it a pretend one,
# until the console is turned off. The menu only notices when it starts.
pretend_tv() {
  # A TV on the HDMI port can show up as DP-1, so any connected screen counts.
  grep -qx connected /sys/class/drm/card*-*/status && return
  local status name
  status=$(ls /sys/class/drm/card*-HDMI-*/status | head -1)
  name=$(basename "$(dirname "$status")"); name=${name#card*-}
  echo on > "$status"
  sleep 1
  wlr-randr --output "$name" --custom-mode 1920x1080@60
  pkill -f "^emulationstation " || true      # its own loop starts it again
  sleep 2
}

if [ "${1:-}" = --screens ]; then
  pretend_tv
  wait_for 40 menu_up || { say "The console's menu didn't come up."; exit 1; }
  sleep 3
  LOG="$APP/data/problems.log"
  for launcher in "$ROMS"/*.sh; do
    game=$(basename "$launcher" .sh)
    rm -f "$LOG"
    curl -s -m 5 -X POST --data-binary "$launcher" "$MENU/launch" >/dev/null || true
    # The page itself says so in the problem log: it's up, and its script runs.
    if ! wait_for "$OPEN_SECONDS" grep -qs " connected  \[the console " "$LOG"; then
      say "$game didn't open."; cat "$LOG" 2>/dev/null || true; exit 1
    fi
    sleep 2
    if grep -E "  error on |  the server failed " "$LOG"; then say "$game opened with errors."; exit 1; fi
    curl -s -m 2 -X POST http://127.0.0.1:8000/api/quit >/dev/null || true
    wait_for 20 not_playing || { say "$game didn't close."; exit 1; }
    say "$game opens and closes"
    sleep 2
  done
fi

ls -t "$BACKUPS"/gamemaster-update-*.tar.gz | tail -n +$(( KEEP + 1 )) | while read -r old; do rm -f "$old"; done
say "Done. The scores are as they were."
