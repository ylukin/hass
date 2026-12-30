"""Nuvo Essentia E6G serial protocol, spoken through a GC-100 serial port.

Commands are `*<command><CR>`; replies are `#<reply><CR><LF>`, `#?` for an
error. Zone commands are answered with the zone's status:

    #Z1,ON,SRC4,VOL60,DND0,LOCK0     (VOL0 is loudest, VOL79 the quietest)
    #Z1,ON,SRC4,MUTE,DND0,LOCK0
    #Z1,OFF
    #ALLOFF

The amplifier also sends status lines unsolicited when a zone is changed from
a keypad; those are skipped. In standby it needs a <CR> to wake up before a
command, and wants 50 ms between commands.
"""

import asyncio
from dataclasses import dataclass
import logging
import re

from .gc100 import Gc100Error, Gc100SerialConnection

_LOGGER = logging.getLogger(__name__)

COMMAND_GAP = 0.05
RESPONSE_TIMEOUT = 2.0
VOLUME_MIN = 79  # Quietest; 0 is loudest.

_LINE = re.compile(rb"#([^\r\n]*)\r\n")
_ZONE_STATUS = re.compile(
    r"Z(?P<zone>\d+),(?P<power>ON|OFF)"
    r"(?:,SRC(?P<source>\d+),(?:VOL(?P<volume>\d+)|(?P<mute>MUTE)))?"
)


class NuvoError(Exception):
    """The amplifier could not be reached or gave an unexpected reply."""


class NuvoCommandError(NuvoError):
    """The amplifier answered `#?`."""


@dataclass(frozen=True)
class ZoneStatus:
    """Status of a zone."""

    power: bool
    source: int | None = None
    # 0 (loudest) to 79; None while muted, when the amplifier does not report it.
    volume: int | None = None
    muted: bool = False


def _zone_matcher(zone: int):
    """Return a matcher for the next status line of a zone, or an error."""

    def match(buffer: bytes) -> int | None:
        for line in _LINE.finditer(buffer):
            text = line.group(1)
            if text in {b"?", b"ALLOFF"} or text.startswith(f"Z{zone},".encode()):
                return line.end()
        return None

    return match


def parse_zone_status(zone: int, raw: bytes) -> ZoneStatus:
    """Parse the status line a zone command was answered with."""
    text = _LINE.findall(raw)[-1].decode("ascii", "replace")
    if text == "?":
        raise NuvoCommandError(f"Zone {zone}: command refused")
    if text == "ALLOFF":
        return ZoneStatus(power=False)
    if (status := _ZONE_STATUS.match(text)) is None or int(status["zone"]) != zone:
        raise NuvoError(f"Zone {zone}: unexpected reply {text!r}")
    if status["power"] == "OFF":
        return ZoneStatus(power=False)
    return ZoneStatus(
        power=True,
        source=int(status["source"]) if status["source"] else None,
        volume=int(status["volume"]) if status["volume"] else None,
        muted=status["mute"] is not None,
    )


class NuvoAmplifier:
    """Client for a Nuvo E6G's serial port behind a GC-100."""

    def __init__(self, host: str, port: int) -> None:
        """Initialize the client."""
        self.connection = Gc100SerialConnection(host, port, command_gap=COMMAND_GAP)

    async def async_close(self) -> None:
        """Close the connection to the gateway."""
        await self.connection.async_close()

    async def async_zone_command(self, zone: int, command: str) -> ZoneStatus:
        """Send `*Z<zone><command>` and return the zone status it is answered with."""
        async with self.connection.lock:
            try:
                # Wake the amplifier in case it is in standby; whatever it
                # answers to the bare <CR> is drained before the command.
                await self.connection.async_write(b"\r")
                await asyncio.sleep(COMMAND_GAP)
                raw = await self.connection.async_exchange(
                    f"*Z{zone}{command}\r".encode("ascii"),
                    _zone_matcher(zone),
                    RESPONSE_TIMEOUT,
                )
            except Gc100Error as err:
                raise NuvoError(str(err)) from err
        return parse_zone_status(zone, raw)

    async def async_status(self, zone: int) -> ZoneStatus:
        """Return the status of a zone."""
        return await self.async_zone_command(zone, "STATUS?")
