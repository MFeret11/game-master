"""Find the laptop's address on the local Wi-Fi, for the join QR code."""

from __future__ import annotations

import socket

# Addresses to ask about. The second is for a network that uses all of 10.x.x.x, where the
# first is its broadcast address and refused. (192.0.2.1 is reserved for examples.)
ASK = ("10.255.255.255", "192.0.2.1")


def lan_ip() -> str:
    """The IP other devices on the Wi-Fi can reach this machine at.

    Connecting a UDP socket sends nothing; it only asks the OS which
    interface it would use, which works with no internet at all.
    """
    for address in ASK:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try:
                s.connect((address, 1))
                return s.getsockname()[0]
            except OSError:
                continue
    return "127.0.0.1"
