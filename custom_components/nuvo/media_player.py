"""Zones of a Nuvo Essentia E6G amplifier, controlled through a GC-100 serial port."""

import asyncio
from collections.abc import Callable, Coroutine
from functools import wraps
import logging
from typing import Any, Concatenate, override

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import VOLUME_MIN, NuvoCommandError, NuvoError, ZoneStatus
from .const import CONF_SOURCES, CONF_ZONES, DEFAULT_NAME, DOMAIN
from .coordinator import NuvoConfigEntry, NuvoCoordinator

_LOGGER = logging.getLogger(__name__)

# Commands are serialized by the connection lock.
PARALLEL_UPDATES = 0

# Time for a zone to power up before it takes the rest of a restore.
RESTORE_POWER_ON_DELAY = 0.2


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NuvoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up a media player for each configured zone."""
    coordinator = entry.runtime_data
    sources = {int(k): v for k, v in entry.data[CONF_SOURCES].items()}
    async_add_entities(
        NuvoZone(coordinator, zone_key, zone_name, sources)
        for zone_key, zone_name in entry.data[CONF_ZONES].items()
    )


def nuvo_command[_T: "NuvoZone", **_P](
    func: Callable[Concatenate[_T, _P], Coroutine[Any, Any, Any]],
) -> Callable[Concatenate[_T, _P], Coroutine[Any, Any, None]]:
    """Turn amplifier errors raised by a command into translated HA errors."""

    @wraps(func)
    async def wrapper(self: _T, *args: _P.args, **kwargs: _P.kwargs) -> None:
        try:
            await func(self, *args, **kwargs)
        except NuvoCommandError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_refused",
                translation_placeholders={"zone": self.zone_name},
            ) from err
        except NuvoError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={
                    "zone": self.zone_name,
                    "error": str(err),
                },
            ) from err

    return wrapper


class NuvoZone(CoordinatorEntity[NuvoCoordinator], MediaPlayerEntity):
    """A zone of the amplifier."""

    _attr_device_class = MediaPlayerDeviceClass.RECEIVER
    _attr_has_entity_name = True
    _attr_supported_features = (
        MediaPlayerEntityFeature.VOLUME_MUTE
        | MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.TURN_ON
        | MediaPlayerEntityFeature.TURN_OFF
        | MediaPlayerEntityFeature.SELECT_SOURCE
    )

    def __init__(
        self,
        coordinator: NuvoCoordinator,
        zone_key: str | int,
        zone_name: str,
        sources: dict[int, str],
    ) -> None:
        """Initialize the zone."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self.zone_id = int(zone_key)
        # Unchanged from earlier versions, so existing entities are kept.
        self._attr_unique_id = f"{entry.entry_id}_{zone_key}"
        self.zone_name = zone_name
        self._attr_name = zone_name
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.data.get(CONF_NAME, DEFAULT_NAME),
            manufacturer="Legrand (Nuvo)",
            model="Essentia E6G",
        )
        self._source_id_name = sources
        self._source_name_id = {name: sid for sid, name in sources.items()}
        self._attr_source_list = [sources[sid] for sid in sorted(sources)]
        # The amplifier does not report the volume while muted.
        self._last_volume: int | None = None
        self._snapshot: dict[str, Any] | None = None

    @property
    @override
    def available(self) -> bool:
        """Return whether the zone answered the last poll."""
        return super().available and self.zone_id in self.coordinator.data

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        if (
            status := self.coordinator.data.get(self.zone_id)
        ) is not None and status.volume is not None:
            self._last_volume = status.volume
        super()._handle_coordinator_update()

    @override
    async def async_added_to_hass(self) -> None:
        """Pick up the volume from the first refresh."""
        await super().async_added_to_hass()
        if (
            status := self.coordinator.data.get(self.zone_id)
        ) is not None and status.volume is not None:
            self._last_volume = status.volume

    @property
    def _status(self) -> ZoneStatus:
        return self.coordinator.data[self.zone_id]

    @property
    @override
    def state(self) -> MediaPlayerState:
        """Return whether the zone is on."""
        return MediaPlayerState.ON if self._status.power else MediaPlayerState.OFF

    @property
    @override
    def source(self) -> str | None:
        """Return the zone's source."""
        if (source := self._status.source) is None:
            return None
        return self._source_id_name.get(source)

    @property
    @override
    def media_title(self) -> str | None:
        """Return the source name as the title."""
        return self.source

    @property
    @override
    def is_volume_muted(self) -> bool | None:
        """Return whether the zone is muted."""
        return self._status.muted if self._status.power else None

    @property
    @override
    def volume_level(self) -> float | None:
        """Return the volume, 0..1 (the amplifier counts 0 loudest to 79 quietest)."""
        if not self._status.power or self._last_volume is None:
            return None
        return (VOLUME_MIN - self._last_volume) / VOLUME_MIN

    async def _async_command(self, command: str) -> None:
        status = await self.coordinator.amplifier.async_zone_command(
            self.zone_id, command
        )
        self.coordinator.async_set_zone_status(self.zone_id, status)

    @override
    @nuvo_command
    async def async_turn_on(self) -> None:
        """Turn the zone on."""
        await self._async_command("ON")

    @override
    @nuvo_command
    async def async_turn_off(self) -> None:
        """Turn the zone off."""
        await self._async_command("OFF")

    @override
    @nuvo_command
    async def async_mute_volume(self, mute: bool) -> None:
        """Mute or unmute the zone."""
        await self._async_command("MUTEON" if mute else "MUTEOFF")

    @override
    @nuvo_command
    async def async_set_volume_level(self, volume: float) -> None:
        """Set the volume, 0..1."""
        level = round((1 - volume) * VOLUME_MIN)
        await self._async_command(f"VOL{max(0, min(VOLUME_MIN, level))}")

    @override
    @nuvo_command
    async def async_volume_up(self) -> None:
        """Turn the volume up one step."""
        await self._async_command("VOL+")

    @override
    @nuvo_command
    async def async_volume_down(self) -> None:
        """Turn the volume down one step."""
        await self._async_command("VOL-")

    @override
    @nuvo_command
    async def async_select_source(self, source: str) -> None:
        """Select the zone's source."""
        if (source_id := self._source_name_id.get(source)) is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_source",
                translation_placeholders={
                    "invalid_source": source,
                    "valid_sources": ", ".join(self._source_name_id),
                },
            )
        await self._async_command(f"SRC{source_id}")

    @callback
    def snapshot(self) -> None:
        """Save the zone's state for `restore`."""
        self._snapshot = {
            "power": self.state is MediaPlayerState.ON,
            "volume": self.volume_level,
            "source": self.source,
            "mute": self.is_volume_muted,
        }
        _LOGGER.debug("Zone %s snapshot: %s", self.zone_id, self._snapshot)

    async def async_restore(self) -> None:
        """Restore the state saved by `snapshot`."""
        if (snapshot := self._snapshot) is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="no_snapshot",
                translation_placeholders={"zone": self.zone_name},
            )
        if not snapshot["power"]:
            await self.async_turn_off()
            return
        await self.async_turn_on()
        await asyncio.sleep(RESTORE_POWER_ON_DELAY)
        if snapshot["source"] in self._source_name_id:
            await self.async_select_source(snapshot["source"])
        if snapshot["volume"] is not None:
            await self.async_set_volume_level(snapshot["volume"])
        if snapshot["mute"] is not None:
            await self.async_mute_volume(snapshot["mute"])
