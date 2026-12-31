#!/bin/bash
# Installs (or updates) Game Master on a Batocera console. Run it on the
# console, from a copy of this repo:   bash batocera/install.sh
# Needs internet the first time (Python libraries, Chromium, the clues).
#
# What it sets up, all under /userdata so Batocera updates keep it:
#   /userdata/gamemaster/app       the app (this repo, without .git)
#   /userdata/gamemaster/venv      its Python libraries
#   /userdata/roms/gmparty         the "Game Master" menu: one launcher per game
#   Chromium (Flatpak)             shows the game full screen
set -e

REPO="$(cd "$(dirname "$0")/.." && pwd)"
GM_HOME=/userdata/gamemaster
ROMS=/userdata/roms/gmparty
ES_CONFIGS=/userdata/system/configs/emulationstation
GAMES=("Game Master Shelf" "Game Master Peril" "Game Master Household Quarrel" "Game Master Cabinet of Challenge")
OLD_GAMES=("Game Master Game Night" "Game Master Trivia" "Game Master Jeopardy" "Game Master Survey Showdown" "Game Master Challenge Roulette" "Game Master Challenge Casino")   # earlier names, removed on update
THEMES=/userdata/themes

echo "Copying the app..."
mkdir -p "$GM_HOME/app"
# The last version's files first, so ones that have been renamed don't stay behind.
if [ "$REPO" != "$GM_HOME/app" ]; then
  for folder in batocera docs games gamemaster static tests tools; do rm -rf "${GM_HOME:?}/app/$folder"; done
fi
# Keep data/ (the clues and the party's saved scores) when updating.
tar -C "$REPO" --exclude=.git --exclude=data --exclude=.venv -cf - . | tar -C "$GM_HOME/app" -xf -
mkdir -p "$GM_HOME/app/data"
chmod +x "$GM_HOME/app/batocera/gm-chain"

echo "Installing the Python libraries..."
[ -x "$GM_HOME/venv/bin/python" ] || python3 -m venv "$GM_HOME/venv"
"$GM_HOME/venv/bin/pip" install -q --disable-pip-version-check fastapi "uvicorn[standard]" segno pyyaml

if [ ! -f "$GM_HOME/app/data/clues.db" ]; then
  echo "Downloading the quiz-show clues (about 80 MB)..."
  (cd "$GM_HOME/app" && GM_DATA="$GM_HOME/app/data" "$GM_HOME/venv/bin/python" -m gamemaster.peril) \
    || echo "Skipped: the first board will download them."
fi

if ! flatpak info org.chromium.Chromium >/dev/null 2>&1; then
  echo "Installing Chromium..."
  flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
  flatpak install -y --noninteractive flathub org.chromium.Chromium
fi

echo "Adding Game Master to the menu..."
cp "$REPO/batocera/es_systems_gmparty.cfg" "$ES_CONFIGS/"
# Batocera only knows the emulator for its own systems: ours run as shell scripts, like Ports.
CONF=/userdata/system/batocera.conf
grep -q "^gmparty.emulator=" "$CONF" || printf 'gmparty.emulator=sh\ngmparty.core=sh\n' >> "$CONF"
# No console bezel around the page: it would cover the edges of the screen.
grep -q "^gmparty.bezel=" "$CONF" || echo "gmparty.bezel=none" >> "$CONF"
mkdir -p "$ROMS/images"
for game in "${OLD_GAMES[@]}"; do rm -f "$ROMS/$game.sh" "$ROMS/$game.sh.keys"; done
rm -f "$ROMS/images/trivia.png" "$ROMS"/images/jeopardy-*.png "$ROMS"/images/survey-*.png "$ROMS"/images/night-*.png
for game in "${GAMES[@]}"; do
  cp "$REPO/batocera/launch.sh" "$ROMS/$game.sh"
  chmod +x "$ROMS/$game.sh"
  rm -f "$ROMS/$game.sh.keys"   # Hotkey + Start stays as the emergency exit
done
cp "$REPO/batocera/gamelist.xml" "$ROMS/gamelist.xml"
# Spotify's own menu entry, to log in the first time, or for music without the shelf.
if flatpak info com.spotify.Client >/dev/null 2>&1; then
  cp "$REPO/batocera/Spotify.sh" /userdata/roms/ports/Spotify.sh
  chmod +x /userdata/roms/ports/Spotify.sh
fi
cp "$REPO"/batocera/art/games/* "$ROMS/images/"

# The system's own art (logo, background, trophy, description) for the
# one4all4one themes, which look it up by the system's theme name, gmparty.
for theme in "$THEMES"/one4all4one*/; do
  media="$theme/_systemmedia"
  [ -d "$media" ] || continue
  mkdir -p "$media/_fanartsysteme/custom" "$media/_fanartsysteme/fresh" "$media/_logosyst/clearlogos" \
           "$media/hardware" "$media/charsystem" "$media/description"
  cp "$REPO/batocera/art/system/fanart.jpg" "$media/_fanartsysteme/custom/gmparty.jpg"
  cp "$REPO/batocera/art/system/fanart.jpg" "$media/_fanartsysteme/fresh/gmparty.jpg"
  cp "$REPO/batocera/art/system/logo.png" "$media/_logosyst/clearlogos/gmparty.png"
  cp "$REPO/batocera/art/system/hardware.png" "$media/hardware/gmparty.png"
  cp "$REPO/batocera/art/system/character.png" "$media/charsystem/gmparty.png"
  cp "$REPO/batocera/art/system/description.xml" "$media/description/gmparty.xml"
done

echo "Reloading the menu..."
curl -s http://127.0.0.1:1234/reloadgames >/dev/null || true
echo "Done. Game Master is in the systems list."
