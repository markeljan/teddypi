"""Through which of his network ports does the line to his voice go, and is that one still up? Somebody pulls out his cable in
the middle of a talk. What comes back over it then is nothing at all, and only silence tells him so, 6 s later. His ports tell
it at once, and he goes on over his Wi-Fi."""

from __future__ import annotations

import fcntl
import socket
import struct
from contextlib import suppress

from teddypi.teddyd.pulse import ports

ADDRESS_OF = 0x8915  # SIOCGIFADDR


def port_of(address: str) -> str:
    """The one with this address, "eth0", or nothing: it is down, or he does not know it (IPv6, a test, a Mac)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        for port in ports():
            with suppress(OSError):  # it has none
                if socket.inet_ntoa(fcntl.ioctl(s, ADDRESS_OF, struct.pack("256s", port.encode()))[20:24]) == address:
                    return port
    return ""


def way_out() -> str:
    """The one that a new line would go through, if it is up. Nothing is sent. For some seconds after his cable has come out his
    computer goes on sending everything there."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s, suppress(OSError):
        s.connect(("1.1.1.1", 443))
        return port_of(s.getsockname()[0])
    return ""
