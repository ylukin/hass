"""Temperature and humidity sensors on an HAI Omni panel."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    CONF_SENSOR_TYPE,
    CONF_ZONE_ID,
    SENSOR_TYPE_HUMIDITY,
    SUBENTRY_TYPE_SENSOR,
)
from .coordinator import HaiConfigEntry
from .entity import HaiSensorEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HaiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors of a config entry."""
    coordinator = entry.runtime_data
    for subentry in entry.get_subentries_of_type(SUBENTRY_TYPE_SENSOR):
        number = int(subentry.data[CONF_ZONE_ID])
        entity: HaiSensorEntity
        if subentry.data.get(CONF_SENSOR_TYPE) == SENSOR_TYPE_HUMIDITY:
            entity = HaiHumiditySensor(coordinator, subentry, number)
        else:
            entity = HaiTemperatureSensor(coordinator, subentry, number)
        async_add_entities([entity], config_subentry_id=subentry.subentry_id)


class HaiTemperatureSensor(HaiSensorEntity, SensorEntity):
    """A temperature zone (Omni auxiliary temperature sensor) or thermostat."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    # The panel reports in 0.5 C steps; whole Fahrenheit degrees would lose that.
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 1

    @property
    def native_value(self) -> float:
        """Return the temperature in Celsius."""
        return self.coordinator.data.sensors[self._number].celsius


class HaiHumiditySensor(HaiSensorEntity, SensorEntity):
    """An Omni humidity sensor, which reports %RH as degrees Fahrenheit."""

    _attr_device_class = SensorDeviceClass.HUMIDITY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_suggested_display_precision = 0

    @property
    def native_value(self) -> int | None:
        """Return the relative humidity; a value outside 0-100 % is a sensor fault."""
        humidity = self.coordinator.data.sensors[self._number].fahrenheit
        return humidity if 0 <= humidity <= 100 else None
