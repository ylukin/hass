"""Base entity for the BenQ projector integration."""

from collections.abc import Callable, Coroutine
from functools import wraps
from typing import Any, Concatenate

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import BenQBlockedError, BenQError, BenQUnsupportedError
from .const import DOMAIN, BenQBusyReason
from .coordinator import BenQCoordinator


class BenQEntity(CoordinatorEntity[BenQCoordinator]):
    """An entity of the projector device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: BenQCoordinator, unique_id_suffix: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{unique_id_suffix}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="BenQ",
            model=coordinator.model,
        )

    @property
    def _is_on(self) -> bool:
        return bool(self.coordinator.data and self.coordinator.data.power)

    def _value(self, item: str) -> str | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.values.get(item)


class BenQSettingEntity(BenQEntity):
    """A setting that can only be read and changed while the projector is on."""

    _item: str

    @property
    def available(self) -> bool:
        """Return whether the projector is on and reported the setting."""
        return (
            super().available
            and self._is_on
            and self._item not in self.coordinator.unsupported
            and self._value(self._item) is not None
        )


def benq_command[_T: BenQEntity, **_P](
    func: Callable[Concatenate[_T, _P], Coroutine[Any, Any, Any]],
) -> Callable[Concatenate[_T, _P], Coroutine[Any, Any, None]]:
    """Turn projector errors raised by a command into translated HA errors."""

    @wraps(func)
    async def wrapper(self: _T, *args: _P.args, **kwargs: _P.kwargs) -> None:
        try:
            await func(self, *args, **kwargs)
        except BenQBlockedError as err:
            reason = self.coordinator.projector.busy_reason()
            if reason is BenQBusyReason.BUSY and not self._is_on:
                translation_key = "standby"
            else:
                translation_key = reason.value
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key=translation_key
            ) from err
        except BenQUnsupportedError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="unsupported",
                translation_placeholders={"error": str(err)},
            ) from err
        except BenQError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err

    return wrapper
