"""Switch platform for the BenQ projector integration: BrilliantColor."""

from typing import Any, override

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import ITEM_BRILLIANT_COLOR, BenQConfigEntry, BenQCoordinator
from .entity import BenQSettingEntity, benq_command

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BenQConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the BrilliantColor switch."""
    async_add_entities([BenQBrilliantColorSwitch(entry.runtime_data)])


class BenQBrilliantColorSwitch(BenQSettingEntity, SwitchEntity):
    """BrilliantColor picture setting."""

    _attr_translation_key = "brilliant_color"
    _item = ITEM_BRILLIANT_COLOR

    def __init__(self, coordinator: BenQCoordinator) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, "brilliant_color")

    @property
    @override
    def is_on(self) -> bool | None:
        """Return whether BrilliantColor is on."""
        if (value := self._value(self._item)) is None:
            return None
        return value == "ON"

    async def _async_set(self, on: bool) -> None:
        reply = await self.coordinator.projector.async_command(
            self._item, "on" if on else "off"
        )
        self.coordinator.async_set_value(self._item, reply)

    @override
    @benq_command
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn BrilliantColor on."""
        await self._async_set(True)

    @override
    @benq_command
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn BrilliantColor off."""
        await self._async_set(False)
