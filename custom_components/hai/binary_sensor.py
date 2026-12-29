"""Zones on an HAI Omni panel."""

import probatio

from homeassistant.components.binary_sensor import (
    DEVICE_CLASSES_SCHEMA,
    PLATFORM_SCHEMA as BINARY_SENSOR_PLATFORM_SCHEMA,
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import (
    CONF_DEVICE_CLASS,
    CONF_HOST,
    CONF_ID,
    CONF_NAME,
    CONF_ZONE,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.entity_platform import (
    AddConfigEntryEntitiesCallback,
    AddEntitiesCallback,
)
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from .const import (
    CONF_ZONE_ID,
    SUBENTRY_TYPE_ZONE,
    ZONE_STATUS_NOT_READY,
    ZONE_STATUS_SECURE,
)
from .coordinator import HaiConfigEntry, HaiCoordinator
from .entity import HaiZoneEntity
from .yaml_import import async_import_yaml

PARALLEL_UPDATES = 0

# Accepted only so existing YAML still validates; it is imported into a config entry.
PLATFORM_SCHEMA = BINARY_SENSOR_PLATFORM_SCHEMA.extend(
    {
        probatio.Required(CONF_HOST): cv.string,
        probatio.Required(CONF_ZONE): probatio.All(
            probatio.EnsureList(),
            [
                {
                    probatio.Required(CONF_ID): probatio.Coerce(int),
                    probatio.Required(CONF_NAME): cv.string,
                    probatio.Required(CONF_DEVICE_CLASS): DEVICE_CLASSES_SCHEMA,
                }
            ],
        ),
    }
)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Import the legacy YAML configuration into a config entry."""
    await async_import_yaml(
        hass,
        "binary_sensor",
        {
            CONF_HOST: config[CONF_HOST],
            "units": [],
            "zones": [
                {
                    CONF_ZONE_ID: zone[CONF_ID],
                    CONF_NAME: zone[CONF_NAME],
                    CONF_DEVICE_CLASS: str(zone[CONF_DEVICE_CLASS]),
                }
                for zone in config[CONF_ZONE]
            ],
        },
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HaiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the zones of a config entry."""
    coordinator = entry.runtime_data
    for subentry in entry.get_subentries_of_type(SUBENTRY_TYPE_ZONE):
        async_add_entities(
            [HaiZone(coordinator, subentry, int(subentry.data[CONF_ZONE_ID]))],
            config_subentry_id=subentry.subentry_id,
        )


class HaiZone(HaiZoneEntity, BinarySensorEntity):
    """An Omni zone; on means not ready (open, or motion detected)."""

    def __init__(
        self, coordinator: HaiCoordinator, subentry: ConfigSubentry, number: int
    ) -> None:
        """Initialize the zone."""
        super().__init__(coordinator, subentry, number)
        if device_class := subentry.data.get(CONF_DEVICE_CLASS):
            self._attr_device_class = BinarySensorDeviceClass(device_class)

    @property
    def is_on(self) -> bool | None:
        """Return true if the zone is not ready."""
        status = self.coordinator.data.zones[self._number].status
        if status == ZONE_STATUS_SECURE:
            return False
        if status == ZONE_STATUS_NOT_READY:
            return True
        # Trouble: the zone's state is not known.
        return None
