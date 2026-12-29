#!/bin/bash
# Spotify: opens the official Spotify app in the background, then goes back to the menu.
# Control the music from the phone of whoever's account it's on (device "BATOCERA").
# Not logged in yet? It stays on screen with the code to scan.
APP=/app/extra/bin/spotify
USERS=/userdata/saves/flatpak/data/.var/app/com.spotify.Client/config/spotify/Users
export XDG_RUNTIME_DIR=/var/run WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-wayland-0} DISPLAY=${DISPLAY:-:0}
open() { pgrep -x spotify >/dev/null; }

if ! open; then
  # Batocera has no desktop session bus, and Spotify quits at once without one of its own.
  # Close what the launcher passes along (copies of its output pipes): while Spotify held
  # them open, the menu waited for it on the loading screen for as long as the music played.
  (
    exec >/tmp/spotify.log 2>&1 </dev/null
    for fd in /proc/$BASHPID/fd/*; do fd=${fd##*/}; (( fd > 2 )) && eval "exec $fd>&-"; done
    exec env -u DBUS_SESSION_BUS_ADDRESS setsid dbus-run-session -- \
      flatpak run --command=$APP com.spotify.Client --no-sandbox
  ) &
  for _ in $(seq 40); do wlrctl toplevel find app_id:spotify 2>/dev/null && break; sleep 0.5; done
  sleep 3
fi
# Logged in: out of the way, behind the menu and the games.
if ls "$USERS" 2>/dev/null | grep -q .; then
  wlrctl toplevel minimize app_id:spotify
fi
exit 0
