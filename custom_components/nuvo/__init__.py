"""Nuvo Essentia E6G multi-zone amplifier, through a Global Caché GC-100 serial port."""

from homeassistant.components.media_player import DOMAIN as MEDIA_PLAYER_DOMAIN
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, service
from homeassistant.helpers.typing import ConfigType

from .api import NuvoAmplifier
from .const import DOMAIN, PLATFORMS, SERVICE_RESTORE, SERVICE_SNAPSHOT
from .coordinator import NuvoConfigEntry, NuvoCoordinator

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the snapshot and restore services."""
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        SERVICE_SNAPSHOT,
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema=None,
        func="snapshot",
    )
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        SERVICE_RESTORE,
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema=None,
        func="async_restore",
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: NuvoConfigEntry) -> None:
    """Set up the amplifier from a config entry."""
    # The options flow changes zone and source names in the entry data.
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))

    amplifier = NuvoAmplifier(entry.data[CONF_HOST], entry.data[CONF_PORT])
    entry.async_on_unload(amplifier.async_close)

    coordinator = NuvoCoordinator(hass, entry, amplifier)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: NuvoConfigEntry) -> None:
    """Unload a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)


async def _async_reload_entry(hass: HomeAssistant, entry: NuvoConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
