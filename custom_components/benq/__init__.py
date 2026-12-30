"""BenQ projector over RS-232, through a Global Caché GC-100 serial port."""

from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, device_registry as dr

from .api import BenQProjector
from .const import DOMAIN, PLATFORMS
from .coordinator import BenQConfigEntry, BenQCoordinator

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup_entry(hass: HomeAssistant, entry: BenQConfigEntry) -> None:
    """Set up the projector from a config entry."""
    projector = BenQProjector(entry.data[CONF_HOST], entry.data[CONF_PORT])
    entry.async_on_unload(projector.async_close)

    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer="BenQ",
    )

    coordinator = BenQCoordinator(hass, entry, projector)
    coordinator.device_id = device.id
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: BenQConfigEntry) -> None:
    """Unload a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
