"""Asyncio transport for one serial port of a Global Caché GC-100 / iTach IP2SL.

Each serial port of the gateway is a raw TCP socket (GC-100: port 4999 for
serial 1, 5000 for serial 2) that accepts a single client connection. Data
written to it is sent out of the serial port, and serial data received is sent
back in packets that the gateway splits at its own timing and buffer limits.

So for every serial port there must be exactly one long-lived connection,
shared by everything that talks to the device behind it, and only one
request/response exchange in flight at a time:

* `Gc100SerialConnection.lock` serializes exchanges; hold it across a sequence
  of commands that must not be interleaved with others.
* Each command is written in a single call, so it reaches the gateway in one
  TCP packet instead of trickling out byte by byte.
* Responses are read until a device-specific `match` function finds a complete
  reply, however the gateway happened to packetize it.
* Stale data (late replies, unsolicited messages) is drained before a command
  is sent, so it cannot be mistaken for the reply.

This file is shared verbatim by the benq and nuvo custom integrations.
"""

import asyncio
from collections.abc import Awaitable, Callable
import contextlib
import logging
import socket
import time

_LOGGER = logging.getLogger(__name__)

CONNECT_TIMEOUT = 5.0
DEFAULT_RESPONSE_TIMEOUT = 3.0
MAX_BUFFER = 4096

# Returns the length of the complete reply at the start of the buffer, or None
# if more data is needed.
type ResponseMatcher = Callable[[bytes], int | None]


class Gc100Error(Exception):
    """Communication with the gateway or the device behind it failed."""


class Gc100ConnectionError(Gc100Error):
    """The gateway could not be reached, or dropped the connection."""


class Gc100TimeoutError(Gc100Error):
    """The device did not answer in time."""


class Gc100SerialConnection:
    """A persistent connection to one serial port of a GC-100 gateway."""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        command_gap: float = 0.05,
        connect_timeout: float = CONNECT_TIMEOUT,
    ) -> None:
        """Initialize the connection; nothing is opened until it is used."""
        self.host = host
        self.port = port
        self.lock = asyncio.Lock()
        self._command_gap = command_gap
        self._connect_timeout = connect_timeout
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._last_write = 0.0

    @property
    def connected(self) -> bool:
        """Return whether the TCP connection is open."""
        return (
            self._writer is not None
            and self._reader is not None
            and not self._writer.is_closing()
            and not self._reader.at_eof()
        )

    async def _async_connect(self) -> None:
        if self.connected:
            return
        await self._async_close()
        _LOGGER.debug("Connecting to %s:%s", self.host, self.port)
        try:
            async with asyncio.timeout(self._connect_timeout):
                reader, writer = await asyncio.open_connection(self.host, self.port)
        except (OSError, TimeoutError) as err:
            raise Gc100ConnectionError(
                f"Cannot connect to {self.host}:{self.port}: {err}"
            ) from err
        if (sock := writer.get_extra_info("socket")) is not None:
            # Notice a gateway that was power cycled while the link was idle.
            with contextlib.suppress(OSError):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        self._reader, self._writer = reader, writer

    async def _async_close(self) -> None:
        writer, self._reader, self._writer = self._writer, None, None
        if writer is None:
            return
        writer.close()
        with contextlib.suppress(OSError, TimeoutError):
            async with asyncio.timeout(1):
                await writer.wait_closed()

    async def async_close(self) -> None:
        """Close the connection, waiting for an exchange in progress to finish."""
        async with self.lock:
            await self._async_close()

    async def _async_drain_stale(self) -> None:
        """Discard anything received since the last exchange."""
        assert self._reader is not None
        while True:
            try:
                # Timeout 0 returns data already buffered without waiting for more.
                async with asyncio.timeout(0):
                    data = await self._reader.read(MAX_BUFFER)
            except TimeoutError:
                return
            if not data:
                raise Gc100ConnectionError("Connection closed by the gateway")
            _LOGGER.debug("%s:%s discarding stale %r", self.host, self.port, data)

    async def _async_write_locked(self, payload: bytes) -> None:
        if (wait := self._last_write + self._command_gap - time.monotonic()) > 0:
            await asyncio.sleep(wait)
        assert self._writer is not None
        _LOGGER.debug("%s:%s >> %r", self.host, self.port, payload)
        self._writer.write(payload)
        await self._writer.drain()
        self._last_write = time.monotonic()

    async def _async_read_locked(self, match: ResponseMatcher, timeout: float) -> bytes:
        assert self._reader is not None
        buffer = b""
        try:
            async with asyncio.timeout(timeout):
                while (length := match(buffer)) is None:
                    data = await self._reader.read(MAX_BUFFER)
                    if not data:
                        raise Gc100ConnectionError("Connection closed by the gateway")
                    buffer = (buffer + data)[-MAX_BUFFER:]
        except TimeoutError as err:
            raise Gc100TimeoutError(
                f"No reply from the device on {self.host}:{self.port}"
                f" (received {buffer!r})"
            ) from err
        _LOGGER.debug("%s:%s << %r", self.host, self.port, buffer)
        # Whatever follows the reply is left in the buffer and drained next time.
        return buffer[:length]

    async def async_write(self, payload: bytes) -> None:
        """Write without waiting for a reply. The caller must hold `lock`."""
        await self._async_run(lambda: self._async_write_locked(payload))

    async def async_exchange(
        self,
        payload: bytes,
        match: ResponseMatcher,
        timeout: float = DEFAULT_RESPONSE_TIMEOUT,
    ) -> bytes:
        """Send a command and return its reply. The caller must hold `lock`."""

        async def _exchange() -> bytes:
            await self._async_drain_stale()
            await self._async_write_locked(payload)
            return await self._async_read_locked(match, timeout)

        return await self._async_run(_exchange)

    async def async_request(
        self,
        payload: bytes,
        match: ResponseMatcher,
        timeout: float = DEFAULT_RESPONSE_TIMEOUT,
    ) -> bytes:
        """Take the lock, send a command and return its reply."""
        async with self.lock:
            return await self.async_exchange(payload, match, timeout)

    async def _async_run[_T](self, func: Callable[[], Awaitable[_T]]) -> _T:
        """Run an exchange, reconnecting once if the connection turns out dead.

        A timeout is not retried: the command may have reached the device, and
        sending it twice could step a volume twice. The connection is closed,
        though, as the gateway may have silently dropped it.
        """
        assert self.lock.locked(), "Gc100SerialConnection.lock must be held"
        for attempt in (1, 2):
            try:
                await self._async_connect()
                return await func()
            except Gc100TimeoutError:
                await self._async_close()
                raise
            except (Gc100ConnectionError, OSError) as err:
                await self._async_close()
                if attempt == 2:
                    if isinstance(err, Gc100ConnectionError):
                        raise
                    raise Gc100ConnectionError(str(err)) from err
                _LOGGER.debug(
                    "%s:%s connection lost (%s), reconnecting",
                    self.host,
                    self.port,
                    err,
                )
        raise AssertionError("unreachable")
