"""Async client for the hai-proxy REST API."""

import asyncio
from dataclasses import dataclass
from http import HTTPStatus
import logging
from typing import Any

import aiohttp

from .const import (
    MAX_CONCURRENT_REQUESTS,
    REQUEST_TIMEOUT,
    UNIT_STATUS_LEVEL_0,
    UNIT_STATUS_OFF,
    UNIT_STATUS_ON,
)

_LOGGER = logging.getLogger(__name__)


class HaiProxyError(Exception):
    """Raised when hai-proxy cannot be reached or returns an unusable answer."""


class HaiProxyNotFoundError(HaiProxyError):
    """Raised when the unit, zone or temperature is not on the Omni panel."""


class HaiProxyAuthError(HaiProxyError):
    """Raised when hai-proxy rejects the API key."""


@dataclass(slots=True)
class UnitState:
    """State of an Omni unit."""

    name: str | None
    status: int


@dataclass(slots=True)
class ZoneState:
    """State of an Omni zone."""

    name: str | None
    status: str


@dataclass(slots=True)
class TemperatureState:
    """Reading of a temperature (or humidity) zone, from one raw panel byte."""

    name: str | None
    fahrenheit: int
    celsius: float


def base_url_from_host(host: str) -> str:
    """Return the API base URL; a bare host name implies https."""
    host = host.strip().rstrip("/")
    if host.startswith(("http://", "https://")):
        return host
    return f"https://{host}"


class HaiProxyClient:
    """Talk to hai-proxy."""

    def __init__(
        self, session: aiohttp.ClientSession, host: str, api_key: str | None
    ) -> None:
        """Initialize the client."""
        self._session = session
        self._base_url = base_url_from_host(host)
        # Entries imported from YAML have no key until the user re-authenticates.
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

    async def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        url = f"{self._base_url}/api/{path}"
        async with self._semaphore:
            try:
                async with self._session.request(
                    method,
                    url,
                    json=payload,
                    headers=self._headers,
                    # A redirect could carry the API key to another host.
                    allow_redirects=False,
                    timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
                ) as resp:
                    if resp.status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
                        raise HaiProxyAuthError(f"{method} {url} was not authorized")
                    if resp.status == HTTPStatus.NOT_FOUND:
                        raise HaiProxyNotFoundError(f"{path} not found")
                    if resp.status >= HTTPStatus.MULTIPLE_CHOICES:
                        raise HaiProxyError(f"{method} {url} returned {resp.status}")
                    # hai-proxy does not always set a JSON content type.
                    data = await resp.json(content_type=None)
            except (TimeoutError, aiohttp.ClientError, ValueError) as err:
                raise HaiProxyError(f"{method} {url} failed: {err!r}") from err
        if not isinstance(data, dict):
            raise HaiProxyError(f"{method} {url} returned {data!r}")
        if "error" in data:
            # Older hai-proxy versions answer 202 with an error body.
            raise HaiProxyError(f"{method} {url} returned error {data['error']}")
        _LOGGER.debug("%s %s %s -> %s", method, url, payload, data)
        return data

    async def get_unit(self, unit_id: int) -> UnitState:
        """Return the state of a unit."""
        data = await self._request("GET", f"light/{unit_id}")
        try:
            status = int(data["brightness_level"])
        except (KeyError, TypeError, ValueError) as err:
            raise HaiProxyError(f"Unexpected unit response {data!r}") from err
        name = data.get("name")
        return UnitState(name=name.strip() if name else None, status=status)

    async def get_zone(self, zone_id: int) -> ZoneState:
        """Return the state of a zone."""
        data = await self._request("GET", f"zone/{zone_id}")
        try:
            status = str(data["zone_status"]).strip()
        except KeyError as err:
            raise HaiProxyError(f"Unexpected zone response {data!r}") from err
        name = data.get("name")
        return ZoneState(name=name.strip() if name else None, status=status)

    async def get_temperature(self, zone_id: int) -> TemperatureState:
        """Return the reading of a temperature or humidity zone."""
        data = await self._request("GET", f"temp/{zone_id}")
        try:
            fahrenheit = int(data["temperature_f"])
            celsius = float(data["temperature_c"])
        except (KeyError, TypeError, ValueError) as err:
            raise HaiProxyError(f"Unexpected temperature response {data!r}") from err
        name = data.get("name")
        return TemperatureState(
            name=name.strip() if name else None, fahrenheit=fahrenheit, celsius=celsius
        )

    async def turn_on(self, unit_id: int) -> int:
        """Turn a unit on; return the resulting unit status."""
        await self._request("PUT", f"light/{unit_id}", {"is_on": True})
        return UNIT_STATUS_ON

    async def turn_off(self, unit_id: int) -> int:
        """Turn a unit off; return the resulting unit status."""
        await self._request("PUT", f"light/{unit_id}", {"is_on": False})
        return UNIT_STATUS_OFF

    async def set_level(self, unit_id: int, level: int) -> int:
        """Set a unit to a level of 0-100 percent; return the resulting unit status."""
        await self._request(
            "PUT", f"light/{unit_id}", {"is_on": True, "brightness_level": level}
        )
        return UNIT_STATUS_LEVEL_0 + level
