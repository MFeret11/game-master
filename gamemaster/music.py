"""Fades the party's playlist, so the night can be heard over it (SPEC §5.10).

On the console the Spotify app plays behind the night (batocera/Spotify.sh). The TV page
says how loud it should be now, and this turns only Spotify up or down, through PipeWire's
pactl. The console's own volume, and the games, stay as they are.

Only with GM_MUSIC=1 (batocera/launch.sh). Without Spotify, or without pactl, it does nothing.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging

log = logging.getLogger("gamemaster.music")
PLAYER = "spotify"          # what the player calls itself
STEPS, STEP_SECONDS = 12, 0.1
FULL = 100


class Music:
    def __init__(self):
        self.level = FULL                       # percent, where it's heading or has got to
        self.fading: asyncio.Task | None = None

    def fade_to(self, level: int) -> None:
        """Start fading; a newer call takes over from wherever this one is."""
        level = max(0, min(FULL, int(level)))
        if self.fading:
            self.fading.cancel()
        self.fading = asyncio.create_task(self._fade(level))

    async def _fade(self, level: int) -> None:
        try:
            found = await self._stream()
            if not found:
                return
            stream, start = found               # as loud as it is now, whoever set it
            for step in range(1, STEPS + 1):
                self.level = round(start + (level - start) * step / STEPS)
                await _pactl("set-sink-input-volume", stream, f"{self.level}%")
                await asyncio.sleep(STEP_SECONDS)
        except (OSError, ValueError, KeyError, StopIteration) as err:    # no pactl, or it answered something else
            log.warning("music: can't fade (%s)", err)

    async def _stream(self) -> tuple[str, int] | None:
        """PipeWire's number for what Spotify is playing, and how loud it is. None if it isn't open."""
        for stream in json.loads(await _pactl("-f", "json", "list", "sink-inputs") or "[]"):
            if stream.get("properties", {}).get("application.name", "").casefold() == PLAYER:
                loud = next(iter(stream["volume"].values()))["value_percent"]
                return str(stream["index"]), int(loud.rstrip("%"))
        return None

    async def stop(self) -> None:
        """Back to full volume when the night closes."""
        if self.fading:
            self.fade_to(FULL)
            with contextlib.suppress(asyncio.CancelledError):
                await self.fading


async def _pactl(*args: str) -> str:
    process = await asyncio.create_subprocess_exec("pactl", *args, stdout=asyncio.subprocess.PIPE,
                                                   stderr=asyncio.subprocess.DEVNULL)
    out, _ = await process.communicate()
    return out.decode(errors="replace")
