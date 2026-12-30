"""Polling coordinator for the Nuvo integration."""

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import NuvoAmplifier, NuvoError, ZoneStatus
from .const import CONF_ZONES, DOMAIN

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(seconds=30)

type NuvoConfigEntry = ConfigEntry[NuvoCoordinator]


class NuvoCoordinator(DataUpdateCoordinator[dict[int, ZoneStatus]]):
    """Poll the status of every configured zone, one after the other."""

    config_entry: NuvoConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: NuvoConfigEntry, amplifier: NuvoAmplifier
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.amplifier = amplifier
        # Keys become strings when the entry is stored.
        self.zone_ids = sorted(int(zone) for zone in entry.data[CONF_ZONES])

    async def _async_update_data(self) -> dict[int, ZoneStatus]:
        data: dict[int, ZoneStatus] = {}
        last_error: NuvoError | None = None
        for zone in self.zone_ids:
            try:
                data[zone] = await self.amplifier.async_status(zone)
            except NuvoError as err:
                _LOGGER.debug("Zone %s status failed: %s", zone, err)
                last_error = err
        if not data and last_error is not None:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(last_error)},
            ) from last_error
        return data

    def async_set_zone_status(self, zone: int, status: ZoneStatus) -> None:
        """Store the status a zone command was answered with."""
        self.async_set_updated_data({**(self.data or {}), zone: status})
