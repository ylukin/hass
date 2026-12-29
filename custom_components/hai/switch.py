"""Switches on an HAI Omni panel."""

from typing import Any

import probatio

from homeassistant.components.switch import (
    PLATFORM_SCHEMA as SWITCH_PLATFORM_SCHEMA,
    SwitchEntity,
)
from homeassistant.const import CONF_DEVICES, CONF_HOST, CONF_ID, CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.entity_platform import (
    AddConfigEntryEntitiesCallback,
    AddEntitiesCallback,
)
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from .const import CONF_UNIT_ID, CONF_UNIT_TYPE, SUBENTRY_TYPE_UNIT, UNIT_TYPE_SWITCH
from .coordinator import HaiConfigEntry
from .entity import HaiUnitEntity, hai_command
from .yaml_import import async_import_yaml

PARALLEL_UPDATES = 0

# Accepted only so existing YAML still validates; it is imported into a config entry.
PLATFORM_SCHEMA = SWITCH_PLATFORM_SCHEMA.extend(
    {
        probatio.Required(CONF_HOST): cv.string,
        probatio.Required(CONF_DEVICES): probatio.All(
            probatio.EnsureList(),
            [
                {
                    probatio.Required(CONF_ID): probatio.Coerce(int),
                    probatio.Required(CONF_NAME): cv.string,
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
        "switch",
        {
            CONF_HOST: config[CONF_HOST],
            "units": [
                {
                    CONF_UNIT_ID: device[CONF_ID],
                    CONF_NAME: device[CONF_NAME],
                    CONF_UNIT_TYPE: UNIT_TYPE_SWITCH,
                }
                for device in config[CONF_DEVICES]
            ],
            "zones": [],
        },
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HaiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switches of a config entry."""
    coordinator = entry.runtime_data
    for subentry in entry.get_subentries_of_type(SUBENTRY_TYPE_UNIT):
        if subentry.data[CONF_UNIT_TYPE] != UNIT_TYPE_SWITCH:
            continue
        async_add_entities(
            [HaiSwitch(coordinator, subentry, int(subentry.data[CONF_UNIT_ID]))],
            config_subentry_id=subentry.subentry_id,
        )


class HaiSwitch(HaiUnitEntity, SwitchEntity):
    """An Omni unit controlling a load that is not a light, such as a timer."""

    _attr_translation_key = "unit"

    @hai_command
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the switch on."""
        self._set_status(await self.coordinator.client.turn_on(self._number))
