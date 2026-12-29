"""The HAI Omni integration, talking to the panel through hai-proxy."""

from homeassistant.const import CONF_API_KEY, CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import HaiProxyClient
from .const import DOMAIN, PLATFORMS
from .coordinator import HaiConfigEntry, HaiCoordinator

CONFIG_SCHEMA = cv.platform_only_config_schema(DOMAIN)


async def async_setup_entry(hass: HomeAssistant, entry: HaiConfigEntry) -> None:
    """Set up a hai-proxy host from a config entry."""
    # Registered first: a YAML import may add subentries while setup is running.
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))

    if not entry.data.get(CONF_API_KEY):
        # Entries created before hai-proxy required an API key, or imported from YAML.
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="api_key_missing"
        )

    client = HaiProxyClient(
        async_get_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data.get(CONF_API_KEY),
    )
    coordinator = HaiCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    hub = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer="HAI / Leviton",
        model="Omni panel via hai-proxy",
    )
    coordinator.hub_device_id = hub.id

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: HaiConfigEntry) -> None:
    """Unload a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)


async def _async_reload_entry(hass: HomeAssistant, entry: HaiConfigEntry) -> None:
    """Reload after a unit or zone is added, changed or removed, or the host changes."""
    await hass.config_entries.async_reload(entry.entry_id)
