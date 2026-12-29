"""Start the server: `uv run python -m gamemaster` (start.command does this)."""

import os
import socket

STOP_SECONDS = 3   # a phone that left the Wi-Fi never says goodbye: don't wait longer for it when stopping


def open_door(port: int) -> socket.socket:
    """Take connections from now on. Loading the app takes a second or so, and a browser that
    comes before it's done just waits, so the console can open one right away (batocera/launch.sh)."""
    try:
        return socket.create_server(("0.0.0.0", port), backlog=128)
    except OSError as err:
        raise SystemExit(f"Can't use port {port}: {os.strerror(err.errno)}. Is Game Master already running?") from None


def main() -> None:
    port = int(os.environ.get("GM_PORT", "8000"))
    door = open_door(port)

    # Only now, because these are what takes the time.
    import uvicorn

    from .app import create_app
    from .netinfo import lan_ip

    config = uvicorn.Config(create_app(port=port), log_level="warning", timeout_graceful_shutdown=STOP_SECONDS)
    print(f"\n  Game Master is running.\n"
          f"  TV:     http://localhost:{port}/tv\n"
          f"  Phones: http://{lan_ip()}:{port}\n"
          f"  Leave this window open. Close it to stop.\n")
    uvicorn.Server(config).run(sockets=[door])


if __name__ == "__main__":
    main()
