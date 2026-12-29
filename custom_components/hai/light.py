"""Lights on an HAI Omni panel."""

from typing import Any

import probatio

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    PLATFORM_SCHEMA as LIGHT_PLATFORM_SCHEMA,
    ColorMode,
    LightEntity,
)
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import CONF_DEVICES, CONF_HOST, CONF_ID, CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.entity_platform import (
    AddConfigEntryEntitiesCallback,
    AddEntitiesCallback,
)
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
from homeassistant.util.color import brightness_to_value, value_to_brightness

from .const import (
    CONF_UNIT_ID,
    CONF_UNIT_TYPE,
    SUBENTRY_TYPE_UNIT,
    UNIT_STATUS_LEVEL_0,
    UNIT_STATUS_LEVEL_100,
    UNIT_STATUS_ON,
    UNIT_TYPE_DIMMER,
    UNIT_TYPE_LIGHT,
)
from .coordinator import HaiConfigEntry, HaiCoordinator
from .entity import HaiUnitEntity, hai_command
from .yaml_import import async_import_yaml

CONF_IS_DIMMER = "is_dimmer"
BRIGHTNESS_SCALE = (1, 100)

# Commands are serialized by the client's semaphore, not per entity.
PARALLEL_UPDATES = 0

# Accepted only so existing YAML still validates; it is imported into a config entry.
PLATFORM_SCHEMA = LIGHT_PLATFORM_SCHEMA.extend(
    {
        probatio.Required(CONF_HOST): cv.string,
        probatio.Required(CONF_DEVICES): probatio.All(
            probatio.EnsureList(),
            [
                {
                    probatio.Required(CONF_ID): probatio.Coerce(int),
                    probatio.Required(CONF_NAME): cv.string,
                    probatio.Optional(CONF_IS_DIMMER, default=False): cv.boolean,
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
        "light",
        {
            CONF_HOST: config[CONF_HOST],
            "units": [
                {
                    CONF_UNIT_ID: device[CONF_ID],
                    CONF_NAME: device[CONF_NAME],
                    CONF_UNIT_TYPE: (
                        UNIT_TYPE_DIMMER if device[CONF_IS_DIMMER] else UNIT_TYPE_LIGHT
                    ),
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
    """Set up the lights of a config entry."""
    coordinator = entry.runtime_data
    for subentry in entry.get_subentries_of_type(SUBENTRY_TYPE_UNIT):
        unit_type = subentry.data[CONF_UNIT_TYPE]
        if unit_type not in (UNIT_TYPE_DIMMER, UNIT_TYPE_LIGHT):
            continue
        async_add_entities(
            [
                HaiLight(
                    coordinator,
                    subentry,
                    int(subentry.data[CONF_UNIT_ID]),
                    dimmable=unit_type == UNIT_TYPE_DIMMER,
                )
            ],
            config_subentry_id=subentry.subentry_id,
        )


class HaiLight(HaiUnitEntity, LightEntity):
    """An Omni unit controlling a light."""

    def __init__(
        self,
        coordinator: HaiCoordinator,
        subentry: ConfigSubentry,
        number: int,
        *,
        dimmable: bool,
    ) -> None:
        """Initialize the light."""
        super().__init__(coordinator, subentry, number)
        self._attr_color_mode = ColorMode.BRIGHTNESS if dimmable else ColorMode.ONOFF
        self._attr_supported_color_modes = {self._attr_color_mode}

    @property
    def brightness(self) -> int | None:
        """Return the brightness, if the panel reports a level."""
        if self._attr_color_mode is not ColorMode.BRIGHTNESS:
            return None
        status = self._status
        if status == UNIT_STATUS_ON:
            return 255
        if UNIT_STATUS_LEVEL_0 < status <= UNIT_STATUS_LEVEL_100:
            return value_to_brightness(BRIGHTNESS_SCALE, status - UNIT_STATUS_LEVEL_0)
        # Off, or a scene/dim/brighten state that carries no level.
        return None

    @hai_command
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the light on, optionally to a brightness."""
        client = self.coordinator.client
        if ATTR_BRIGHTNESS in kwargs and self._attr_color_mode is ColorMode.BRIGHTNESS:
            level = max(
                1, round(brightness_to_value(BRIGHTNESS_SCALE, kwargs[ATTR_BRIGHTNESS]))
            )
            self._set_status(await client.set_level(self._number, level))
        else:
            self._set_status(await client.turn_on(self._number))
