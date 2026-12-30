"""Media player platform for the BenQ projector integration."""

from typing import override

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, VOLUME_MAX
from .coordinator import (
    ITEM_MUTE,
    ITEM_SOURCE,
    ITEM_VOLUME,
    BenQConfigEntry,
    BenQCoordinator,
)
from .entity import BenQEntity, benq_command

PARALLEL_UPDATES = 1

# Inputs of the W1080ST: source translation key -> value to send.
SOURCE_TO_VALUE: dict[str, str] = {
    "hdmi_1": "hdmi",
    "hdmi_2": "hdmi2",
    "pc": "RGB",
    "component": "ypbr",
    "video": "vid",
    "s_video": "svid",
}
# Upper-case value the projector reports -> source translation key.
VALUE_TO_SOURCE: dict[str, str] = {
    value.upper(): source for source, value in SOURCE_TO_VALUE.items()
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BenQConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the projector media player."""
    async_add_entities([BenQMediaPlayer(entry.runtime_data)])


class BenQMediaPlayer(BenQEntity, MediaPlayerEntity):
    """The projector: power, input and speaker."""

    _attr_name = None
    _attr_device_class = MediaPlayerDeviceClass.PROJECTOR
    _attr_translation_key = "projector"
    _attr_source_list = list(SOURCE_TO_VALUE)
    _attr_supported_features = (
        MediaPlayerEntityFeature.TURN_ON
        | MediaPlayerEntityFeature.TURN_OFF
        | MediaPlayerEntityFeature.SELECT_SOURCE
        | MediaPlayerEntityFeature.VOLUME_MUTE
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.VOLUME_SET
    )
    _attr_volume_step = 1 / VOLUME_MAX

    def __init__(self, coordinator: BenQCoordinator) -> None:
        """Initialize the media player."""
        super().__init__(coordinator, "media_player")

    @property
    @override
    def state(self) -> MediaPlayerState | None:
        """Return the power state."""
        if (data := self.coordinator.data) is None or data.power is None:
            return None
        return MediaPlayerState.ON if data.power else MediaPlayerState.OFF

    @property
    @override
    def source(self) -> str | None:
        """Return the current input."""
        if (value := self._value(ITEM_SOURCE)) is None:
            return None
        return VALUE_TO_SOURCE.get(value)

    @property
    @override
    def is_volume_muted(self) -> bool | None:
        """Return whether the speaker is muted."""
        if (value := self._value(ITEM_MUTE)) is None:
            return None
        return value == "ON"

    @property
    @override
    def volume_level(self) -> float | None:
        """Return the speaker volume, 0..1."""
        if (value := self._value(ITEM_VOLUME)) is None or not value.isdigit():
            return None
        return min(int(value), VOLUME_MAX) / VOLUME_MAX

    @override
    @benq_command
    async def async_turn_on(self) -> None:
        """Turn the projector on."""
        await self.coordinator.projector.async_power_on()
        self.coordinator.async_set_power(True)
        # The settings are only readable once it is on; fetch them now.
        await self.coordinator.async_request_refresh()

    @override
    @benq_command
    async def async_turn_off(self) -> None:
        """Turn the projector off."""
        await self.coordinator.projector.async_power_off()
        self.coordinator.async_set_power(False)

    @override
    @benq_command
    async def async_select_source(self, source: str) -> None:
        """Select an input."""
        if (value := SOURCE_TO_VALUE.get(source)) is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_source",
                translation_placeholders={
                    "invalid_source": source,
                    "valid_sources": ", ".join(SOURCE_TO_VALUE),
                },
            )
        reply = await self.coordinator.projector.async_command(ITEM_SOURCE, value)
        self.coordinator.async_set_value(ITEM_SOURCE, reply)

    @override
    @benq_command
    async def async_mute_volume(self, mute: bool) -> None:
        """Mute or unmute the speaker."""
        reply = await self.coordinator.projector.async_command(
            ITEM_MUTE, "on" if mute else "off"
        )
        self.coordinator.async_set_value(ITEM_MUTE, reply)

    async def _async_step_volume(self, steps: int) -> None:
        projector = self.coordinator.projector
        for _ in range(abs(steps)):
            await projector.async_command(ITEM_VOLUME, "+" if steps > 0 else "-")
        self.coordinator.async_set_value(
            ITEM_VOLUME, await projector.async_query(ITEM_VOLUME)
        )

    @override
    @benq_command
    async def async_volume_up(self) -> None:
        """Turn the volume up one step."""
        await self._async_step_volume(1)

    @override
    @benq_command
    async def async_volume_down(self) -> None:
        """Turn the volume down one step."""
        await self._async_step_volume(-1)

    @override
    @benq_command
    async def async_set_volume_level(self, volume: float) -> None:
        """Set the volume; the projector only steps it, so step to the target."""
        current = await self.coordinator.projector.async_query(ITEM_VOLUME)
        if not current.isdigit():
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="volume_unknown"
            )
        await self._async_step_volume(round(volume * VOLUME_MAX) - int(current))
