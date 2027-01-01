"""Polling coordinator for the HAI Omni integration."""

import asyncio
from dataclasses import dataclass, field
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    HaiProxyAuthError,
    HaiProxyClient,
    HaiProxyError,
    TemperatureState,
    UnitState,
    ZoneState,
)
from .const import (
    CONF_UNIT_ID,
    CONF_ZONE_ID,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    SUBENTRY_TYPE_SENSOR,
    SUBENTRY_TYPE_UNIT,
    SUBENTRY_TYPE_ZONE,
)

_LOGGER = logging.getLogger(__name__)

type HaiConfigEntry = ConfigEntry[HaiCoordinator]


@dataclass
class HaiData:
    """Latest known state of the configured units, zones and sensors."""

    units: dict[int, UnitState] = field(default_factory=dict)
    zones: dict[int, ZoneState] = field(default_factory=dict)
    sensors: dict[int, TemperatureState] = field(default_factory=dict)


class HaiCoordinator(DataUpdateCoordinator[HaiData]):
    """Poll hai-proxy for every configured unit, zone and sensor."""

    config_entry: HaiConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: HaiConfigEntry, client: HaiProxyClient
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=DEFAULT_SCAN_INTERVAL,
        )
        self.client = client
        self.hub_device_id: str | None = None
        self.unit_ids = sorted(
            int(sub.data[CONF_UNIT_ID])
            for sub in entry.get_subentries_of_type(SUBENTRY_TYPE_UNIT)
        )
        self.zone_ids = sorted(
            int(sub.data[CONF_ZONE_ID])
            for sub in entry.get_subentries_of_type(SUBENTRY_TYPE_ZONE)
        )
        self.sensor_ids = sorted(
            int(sub.data[CONF_ZONE_ID])
            for sub in entry.get_subentries_of_type(SUBENTRY_TYPE_SENSOR)
        )

    async def _async_update_data(self) -> HaiData:
        if not self.unit_ids and not self.zone_ids and not self.sensor_ids:
            return HaiData()

        unit_results, zone_results, sensor_results = await asyncio.gather(
            asyncio.gather(
                *(self.client.get_unit(uid) for uid in self.unit_ids),
                return_exceptions=True,
            ),
            asyncio.gather(
                *(self.client.get_zone(zid) for zid in self.zone_ids),
                return_exceptions=True,
            ),
            asyncio.gather(
                *(self.client.get_temperature(sid) for sid in self.sensor_ids),
                return_exceptions=True,
            ),
        )

        data = HaiData()
        errors: list[BaseException] = []
        for uid, result in zip(self.unit_ids, unit_results, strict=True):
            if isinstance(result, UnitState):
                data.units[uid] = result
            else:
                errors.append(result)
                _LOGGER.debug("Unit %s update failed: %s", uid, result)
        for zid, result in zip(self.zone_ids, zone_results, strict=True):
            if isinstance(result, ZoneState):
                data.zones[zid] = result
            else:
                errors.append(result)
                _LOGGER.debug("Zone %s update failed: %s", zid, result)
        for sid, result in zip(self.sensor_ids, sensor_results, strict=True):
            if isinstance(result, TemperatureState):
                data.sensors[sid] = result
            else:
                errors.append(result)
                _LOGGER.debug("Sensor %s update failed: %s", sid, result)

        for err in errors:
            if isinstance(err, HaiProxyAuthError):
                # Starts the reauth flow and marks every entity unavailable.
                raise ConfigEntryAuthFailed(
                    translation_domain=DOMAIN, translation_key="auth_failed"
                ) from err
            if not isinstance(err, HaiProxyError):
                raise err
        if not data.units and not data.zones and not data.sensors:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="update_failed"
            ) from (errors[0] if errors else None)
        return data
