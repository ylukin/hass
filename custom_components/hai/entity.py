"""Base entity for the HAI Omni integration."""

from collections.abc import Awaitable, Callable
from functools import wraps
from typing import Any, Concatenate

from homeassistant.config_entries import ConfigSubentry
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import HaiProxyAuthError, HaiProxyError, HaiProxyNotFoundError
from .const import DOMAIN, UNIT_STATUS_LEVEL_0, UNIT_STATUS_OFF
from .coordinator import HaiCoordinator


class HaiEntity(CoordinatorEntity[HaiCoordinator]):
    """An Omni unit, zone or sensor; each one is its own device below the panel."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(
        self,
        coordinator: HaiCoordinator,
        subentry: ConfigSubentry,
        kind: str,
        number: int,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._number = number
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{kind}_{number}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._attr_unique_id)},
            name=subentry.title,
            manufacturer="HAI / Leviton",
            model=f"Omni {kind}",
            serial_number=str(number),
            via_device_id=coordinator.hub_device_id,
        )


def hai_command[_T: HaiEntity, **_P](
    func: Callable[Concatenate[_T, _P], Awaitable[Any]],
) -> Callable[Concatenate[_T, _P], Awaitable[None]]:
    """Turn hai-proxy errors raised by a command into translated HA errors."""

    @wraps(func)
    async def wrapper(self: _T, *args: _P.args, **kwargs: _P.kwargs) -> None:
        try:
            await func(self, *args, **kwargs)
        except HaiProxyAuthError as err:
            self.coordinator.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from err
        except HaiProxyNotFoundError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="not_found",
                translation_placeholders={"number": str(self._number)},
            ) from err
        except HaiProxyError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"number": str(self._number)},
            ) from err

    return wrapper


class HaiUnitEntity(HaiEntity):
    """An Omni unit (light or switch)."""

    def __init__(
        self, coordinator: HaiCoordinator, subentry: ConfigSubentry, number: int
    ) -> None:
        """Initialize the unit."""
        super().__init__(coordinator, subentry, "unit", number)

    @property
    def available(self) -> bool:
        """Return if the unit's last poll succeeded."""
        return super().available and self._number in self.coordinator.data.units

    @property
    def _status(self) -> int:
        return self.coordinator.data.units[self._number].status

    @property
    def is_on(self) -> bool:
        """Return true if the unit is on."""
        return self._status not in (UNIT_STATUS_OFF, UNIT_STATUS_LEVEL_0)

    def _set_status(self, status: int) -> None:
        """Store the status hai-proxy confirmed; the next poll corrects it if needed."""
        if (unit := self.coordinator.data.units.get(self._number)) is not None:
            unit.status = status
        self.async_write_ha_state()

    @hai_command
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the unit off."""
        self._set_status(await self.coordinator.client.turn_off(self._number))


class HaiZoneEntity(HaiEntity):
    """An Omni zone."""

    def __init__(
        self, coordinator: HaiCoordinator, subentry: ConfigSubentry, number: int
    ) -> None:
        """Initialize the zone."""
        super().__init__(coordinator, subentry, "zone", number)

    @property
    def available(self) -> bool:
        """Return if the zone's last poll succeeded."""
        return super().available and self._number in self.coordinator.data.zones


class HaiSensorEntity(HaiEntity):
    """A zone that reports a temperature (or humidity) reading."""

    def __init__(
        self, coordinator: HaiCoordinator, subentry: ConfigSubentry, number: int
    ) -> None:
        """Initialize the sensor."""
        # Its own kind, so a zone can also be set up as a binary sensor.
        super().__init__(coordinator, subentry, "sensor", number)

    @property
    def available(self) -> bool:
        """Return if the sensor's last poll succeeded."""
        return super().available and self._number in self.coordinator.data.sensors
