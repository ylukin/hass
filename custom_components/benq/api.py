"""BenQ projector RS-232 protocol, spoken through a GC-100 serial port.

A command is `<CR>*item=value#<CR>`, with value `?` for a query. The projector
echoes the command as received and then answers `*ITEM=VALUE#` in upper case,
or with one of the errors below instead of `ITEM=VALUE`:

* `Illegal format`: the projector did not understand the command.
* `Unsupported item`: this model does not have the item, or not in this state.
* `Block item`: the projector is busy (warming up or cooling down), or in
  standby, where it only accepts power commands and queries.
"""

import asyncio
import contextlib
from datetime import datetime
import logging
import re

from homeassistant.util import dt as dt_util

from .const import COOL_DOWN_TIME, POWER_OFF_CONFIRM_DELAY, WARM_UP_TIME, BenQBusyReason
from .gc100 import Gc100Error, Gc100SerialConnection, Gc100TimeoutError

_LOGGER = logging.getLogger(__name__)

# Replies come within ~100 ms. Some changes are never answered, only echoed
# (the W1080ST does that for picture mode); those are verified by reading the
# item back, a few times while the projector applies the change.
RESPONSE_TIMEOUT = 3.0
VERIFY_ATTEMPTS = 5
VERIFY_INTERVAL = 1.0
# Leave the projector a moment between commands; its UART has no flow control.
COMMAND_GAP = 0.1

_TOKEN = re.compile(rb"\*([^*#\r\n]*)#")

ERROR_BLOCKED = "BLOCK ITEM"
ERROR_UNSUPPORTED = "UNSUPPORTED ITEM"
ERROR_ILLEGAL = "ILLEGAL FORMAT"


class BenQError(Exception):
    """The projector could not be reached or gave an unexpected reply."""


class BenQBlockedError(BenQError):
    """The projector refused the command because it is busy or in standby."""


class BenQUnsupportedError(BenQError):
    """The projector does not support the item."""


class BenQTimeoutError(BenQError):
    """The projector did not answer, as while it powers up."""


def _reply_matcher(command: bytes):
    """Return a matcher for the first `*...#` token that is not the echo."""
    echo = b"*" + command + b"#"

    def match(buffer: bytes) -> int | None:
        for token in _TOKEN.finditer(buffer):
            if token.group(0) != echo:
                return token.end()
        return None

    return match


class BenQProjector:
    """Client for a BenQ projector's RS-232 port behind a GC-100."""

    def __init__(self, host: str, port: int) -> None:
        """Initialize the client."""
        self.connection = Gc100SerialConnection(host, port, command_gap=COMMAND_GAP)
        self._powered_on_at: datetime | None = None
        self._powered_off_at: datetime | None = None

    async def async_close(self) -> None:
        """Close the connection to the gateway."""
        await self.connection.async_close()

    async def _async_command_locked(self, item: str, value: str) -> str:
        """Send `*item=value#` and return the value of the reply."""
        command = f"{item}={value}".encode("ascii")
        try:
            raw = await self.connection.async_exchange(
                b"\r*" + command + b"#\r",
                _reply_matcher(command),
                RESPONSE_TIMEOUT,
            )
        except Gc100TimeoutError as err:
            raise BenQTimeoutError(str(err)) from err
        except Gc100Error as err:
            raise BenQError(str(err)) from err

        token = _TOKEN.findall(raw)[-1].decode("ascii", "replace").strip()
        error = token.upper()
        if error == ERROR_BLOCKED:
            raise BenQBlockedError(f"{item}={value}: {token}")
        if error in (ERROR_UNSUPPORTED, ERROR_ILLEGAL):
            raise BenQUnsupportedError(f"{item}={value}: {token}")
        key, sep, reply_value = token.partition("=")
        if not sep or key.upper() != item.upper():
            raise BenQError(f"Unexpected reply to {item}={value}: {token!r}")
        return reply_value.strip().upper()

    async def _async_verify_locked(self, item: str, value: str) -> str:
        """Read an unanswered change back; return the value once it took effect."""
        expected = value.upper()
        current: str | None = None
        for _ in range(VERIFY_ATTEMPTS):
            await asyncio.sleep(VERIFY_INTERVAL)
            try:
                current = await self._async_command_locked(item, "?")
            except BenQBlockedError:
                # Still applying the change.
                continue
            if current == expected:
                _LOGGER.debug("%s=%s not answered, but took effect", item, value)
                return current
        raise BenQTimeoutError(
            f"{item}={value} was not answered, and {item} reads {current or 'nothing'}"
        )

    async def async_command(self, item: str, value: str) -> str:
        """Send a command and return the value of the reply, upper case."""
        async with self.connection.lock:
            try:
                return await self._async_command_locked(item, value)
            except BenQTimeoutError:
                if value == "?":
                    raise
                return await self._async_verify_locked(item, value)

    async def async_query(self, item: str) -> str:
        """Return the current value of an item, upper case."""
        return await self.async_command(item, "?")

    async def async_power_on(self) -> None:
        """Turn the projector on."""
        await self.async_command("pow", "on")
        self._powered_on_at = dt_util.utcnow()
        self._powered_off_at = None

    async def async_power_off(self) -> None:
        """Turn the projector off, confirming with a second off command.

        Holds the lock throughout, so nothing else is sent in between.
        """
        async with self.connection.lock:
            await self._async_command_locked("pow", "off")
            self._powered_off_at = dt_util.utcnow()
            self._powered_on_at = None
            await asyncio.sleep(POWER_OFF_CONFIRM_DELAY)
            # Refused if already cooling down: the first command was enough.
            with contextlib.suppress(BenQBlockedError):
                await self._async_command_locked("pow", "off")

    def in_transition(self) -> bool:
        """Return whether a power command was sent recently enough to be in effect."""
        return self.busy_reason() is not BenQBusyReason.BUSY

    def busy_reason(self) -> BenQBusyReason:
        """Return the likely reason for a "Block item" reply."""
        now = dt_util.utcnow()
        if self._powered_on_at and now - self._powered_on_at < WARM_UP_TIME:
            return BenQBusyReason.WARMING_UP
        if self._powered_off_at and now - self._powered_off_at < COOL_DOWN_TIME:
            return BenQBusyReason.COOLING_DOWN
        return BenQBusyReason.BUSY
