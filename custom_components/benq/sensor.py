"""Sensor platform for the BenQ projector integration: lamp hours."""

from typing import override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import ITEM_LAMP_HOURS, BenQConfigEntry, BenQCoordinator
from .entity import BenQEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BenQConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the lamp hours sensor."""
    async_add_entities([BenQLampHoursSensor(entry.runtime_data)])


class BenQLampHoursSensor(BenQEntity, SensorEntity):
    """Hours the lamp has been used; also known while the projector is off."""

    _attr_translation_key = "lamp_hours"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.HOURS
    _attr_suggested_unit_of_measurement = UnitOfTime.HOURS
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: BenQCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, "lamp_hours")

    @property
    @override
    def available(self) -> bool:
        """Return whether the lamp hours are known."""
        return (
            super().available
            and ITEM_LAMP_HOURS not in self.coordinator.unsupported
            and self.native_value is not None
        )

    @property
    @override
    def native_value(self) -> int | None:
        """Return the lamp hours."""
        if (value := self._value(ITEM_LAMP_HOURS)) is None or not value.isdigit():
            return None
        return int(value)
