"""Start the server: `uv run python -m gamemaster` (start.command does this)."""

import os
import socket

from .short_name import WEB_PORT, wanted

STOP_SECONDS = 3   # a phone that left the Wi-Fi never says goodbye: don't wait longer for it when stopping


def open_door(port: int) -> socket.socket:
    """Take connections from now on. Loading the app takes a second or so, and a browser that
    comes before it's done just waits, so the console can open one right away (batocera/launch.sh)."""
    try:
        return socket.create_server(("0.0.0.0", port), backlog=128)
    except OSError as err:
        raise SystemExit(f"Can't use port {port}: {os.strerror(err.errno)}. Is Game Master already running?") from None


def open_short_door() -> list[socket.socket]:
    """The short address has no port in it, so it comes in at 80. If that's taken, there's just no short address."""
    try:
        return [socket.create_server(("0.0.0.0", WEB_PORT), backlog=128)] if wanted() else []
    except OSError as err:
        print(f"  No short address: can't use port {WEB_PORT} ({os.strerror(err.errno)}).")
        os.environ.pop("GM_SHORT_NAME")
        return []


def main() -> None:
    port = int(os.environ.get("GM_PORT", "8000"))
    doors = [open_door(port), *open_short_door()]

    # Only now, because these are what takes the time.
    import uvicorn

    from .app import create_app
    from .netinfo import lan_ip

    config = uvicorn.Config(create_app(port=port), log_level="warning", timeout_graceful_shutdown=STOP_SECONDS)
    print(f"\n  Game Master is running.\n"
          f"  TV:     http://localhost:{port}/tv\n"
          f"  Phones: http://{lan_ip()}:{port}\n"
          f"  Leave this window open. Close it to stop.\n")
    uvicorn.Server(config).run(sockets=doors)


if __name__ == "__main__":
    main()
