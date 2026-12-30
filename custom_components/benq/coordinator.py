"""Polling coordinator for the BenQ projector integration."""

from dataclasses import dataclass, field, replace
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    BenQBlockedError,
    BenQError,
    BenQProjector,
    BenQTimeoutError,
    BenQUnsupportedError,
)
from .const import DOMAIN, SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)

type BenQConfigEntry = ConfigEntry[BenQCoordinator]

ITEM_POWER = "pow"
ITEM_SOURCE = "sour"
ITEM_MUTE = "mute"
ITEM_VOLUME = "vol"
ITEM_LAMP_HOURS = "ltim"
ITEM_MODEL = "modelname"
ITEM_PICTURE_MODE = "appmod"
ITEM_LAMP_MODE = "lampm"
ITEM_ASPECT = "asp"
ITEM_COLOR_TEMP = "ct"
ITEM_BRILLIANT_COLOR = "BC"

# Polled while the projector is on; in standby it answers "Block item".
POLLED_WHEN_ON = (
    ITEM_SOURCE,
    ITEM_MUTE,
    ITEM_VOLUME,
    ITEM_PICTURE_MODE,
    ITEM_LAMP_MODE,
    ITEM_ASPECT,
    ITEM_COLOR_TEMP,
    ITEM_BRILLIANT_COLOR,
)
# Polled in any state; kept from the last answer if refused.
POLLED_ALWAYS = (ITEM_LAMP_HOURS,)


@dataclass(frozen=True)
class BenQData:
    """Latest known state of the projector.

    `values` holds the upper-case reply value of every item that was answered.
    """

    power: bool | None = None
    values: dict[str, str] = field(default_factory=dict)


class BenQCoordinator(DataUpdateCoordinator[BenQData]):
    """Poll the projector over its RS-232 port."""

    config_entry: BenQConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: BenQConfigEntry, projector: BenQProjector
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.projector = projector
        # Items the projector rejected as unsupported are not polled again.
        self.unsupported: set[str] = set()
        self.model: str | None = None
        self.device_id: str | None = None

    async def _async_query(self, item: str, values: dict[str, str]) -> None:
        """Query an item into values, keeping the last value if it is refused."""
        if item in self.unsupported:
            return
        try:
            values[item] = await self.projector.async_query(item)
        except BenQUnsupportedError:
            _LOGGER.debug("Projector does not support %s, no longer polling it", item)
            self.unsupported.add(item)
            values.pop(item, None)
        except BenQBlockedError:
            # Busy, or a picture setting while there is no input signal.
            _LOGGER.debug("Projector refused %s query", item)

    async def _async_update_data(self) -> BenQData:
        previous = self.data or BenQData()
        values = dict(previous.values)
        try:
            try:
                power: bool | None = (
                    await self.projector.async_query(ITEM_POWER)
                ) == "ON"
            except BenQBlockedError:
                # Warming up or cooling down: no change until it settles.
                return replace(previous, values=values)
            except BenQTimeoutError:
                if not self.projector.in_transition():
                    raise
                # It does not answer at all for a few seconds after power on.
                _LOGGER.debug("Projector not answering while powering up or down")
                return replace(previous, values=values)

            try:
                for item in POLLED_ALWAYS:
                    await self._async_query(item, values)
                if power:
                    for item in POLLED_WHEN_ON:
                        await self._async_query(item, values)
            except BenQTimeoutError as err:
                # It answered the power query, so it is there: keep the last
                # values rather than marking everything unavailable.
                _LOGGER.debug("Projector stopped answering mid-poll: %s", err)
                return BenQData(power=power, values=values)
            if self.model is None and ITEM_MODEL not in self.unsupported:
                await self._async_query(ITEM_MODEL, values)
                if model := values.get(ITEM_MODEL):
                    self._async_set_model(model)
        except BenQError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        return BenQData(power=power, values=values)

    def _async_set_model(self, model: str) -> None:
        """Record the model name the projector reported on its device."""
        self.model = model
        if self.device_id is not None:
            dr.async_get(self.hass).async_update_device(self.device_id, model=model)

    def async_set_value(self, item: str, value: str) -> None:
        """Store a value the projector confirmed in its reply."""
        data = self.data or BenQData()
        self.async_set_updated_data(
            replace(data, values={**data.values, item: value.upper()})
        )

    def async_set_power(self, power: bool) -> None:
        """Store the power state after a power command."""
        self.async_set_updated_data(replace(self.data or BenQData(), power=power))
