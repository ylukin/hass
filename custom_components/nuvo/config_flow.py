"""Config flow for the Nuvo Multi-Zone Amplifier integration."""

from collections.abc import Mapping
import logging
from typing import Any, override

import probatio

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers import selector

from .api import NuvoAmplifier, NuvoCommandError, NuvoError
from .const import (
    CONF_SOURCES,
    CONF_ZONES,
    DEFAULT_NAME,
    DEFAULT_PORT,
    DOMAIN,
    SOURCE_IDS,
    ZONE_IDS,
)
from .gc100 import Gc100TimeoutError

_LOGGER = logging.getLogger(__name__)

CONNECTION_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): selector.TextSelector(),
        probatio.Required(CONF_PORT, default=DEFAULT_PORT): probatio.Port(),
    }
)
NAMES_SCHEMA = probatio.Schema(
    {
        probatio.Optional(CONF_NAME, default=DEFAULT_NAME): selector.TextSelector(),
        **{
            probatio.Optional(f"zone_{zone_id}"): selector.TextSelector()
            for zone_id in ZONE_IDS
        },
        **{
            probatio.Optional(f"source_{source_id}"): selector.TextSelector()
            for source_id in SOURCE_IDS
        },
    }
)
USER_SCHEMA = CONNECTION_SCHEMA.extend(NAMES_SCHEMA.schema)


def _names_from_input(user_input: Mapping[str, Any]) -> dict[str, Any]:
    """Return the entry data for the name, zone and source fields of a form."""
    zones = {
        zone_id: name
        for zone_id in ZONE_IDS
        if (name := (user_input.get(f"zone_{zone_id}") or "").strip())
    }
    sources = {
        source_id: name
        for source_id in SOURCE_IDS
        if (name := (user_input.get(f"source_{source_id}") or "").strip())
    }
    return {
        CONF_NAME: (user_input.get(CONF_NAME) or DEFAULT_NAME).strip(),
        CONF_ZONES: zones,
        CONF_SOURCES: sources,
    }


def _form_values(data: Mapping[str, Any]) -> dict[str, Any]:
    """Return form values for entry data; stored zone and source keys are strings."""
    values: dict[str, Any] = {
        key: data[key] for key in (CONF_NAME, CONF_HOST, CONF_PORT) if key in data
    }
    for zone_id, name in data.get(CONF_ZONES, {}).items():
        values[f"zone_{zone_id}"] = name
    for source_id, name in data.get(CONF_SOURCES, {}).items():
        values[f"source_{source_id}"] = name
    return values


async def _async_validate(host: str, port: int) -> str | None:
    """Return an error key, or None if an amplifier answers at host:port.

    The gateway accepts one connection per serial port, so this only works
    while no config entry is connected to the same port.
    """
    amplifier = NuvoAmplifier(host, port)
    try:
        await amplifier.async_status(1)
    except NuvoCommandError:
        # "#?" still proves an amplifier is listening.
        return None
    except NuvoError as err:
        _LOGGER.debug("Validating %s:%s failed: %s", host, port, err)
        if isinstance(err.__cause__, Gc100TimeoutError):
            return "no_response"
        return "cannot_connect"
    except Exception:
        _LOGGER.exception("Unexpected error validating %s:%s", host, port)
        return "unknown"
    finally:
        await amplifier.async_close()
    return None


class NuvoConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up a Nuvo amplifier on a GC-100 serial port."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the gateway's address and serial port, and the names to use."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = user_input[CONF_PORT]
            self._async_abort_entries_match({CONF_HOST: host, CONF_PORT: port})
            if not (error := await _async_validate(host, port)):
                data = {
                    CONF_HOST: host,
                    CONF_PORT: port,
                    **_names_from_input(user_input),
                }
                return self.async_create_entry(title=data[CONF_NAME], data=data)
            errors["base"] = error

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the gateway's address or serial port."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = user_input[CONF_PORT]
            unchanged = host == entry.data[CONF_HOST] and port == entry.data[CONF_PORT]
            if not unchanged:
                self._async_abort_entries_match({CONF_HOST: host, CONF_PORT: port})
            # While loaded, the entry holds the port's only connection, so a
            # test connection to the same port would be refused.
            if unchanged and entry.state is ConfigEntryState.LOADED:
                error = None
            else:
                error = await _async_validate(host, port)
            if error is None:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_HOST: host, CONF_PORT: port}
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                CONNECTION_SCHEMA, user_input or entry.data
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the flow to rename the amplifier, its zones and sources."""
        return NuvoOptionsFlowHandler()


class NuvoOptionsFlowHandler(OptionsFlow):
    """Rename the amplifier, its zones and sources."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the names; a blank zone is removed."""
        if user_input is not None:
            # Zone and source names are entry data; the update listener reloads.
            self.hass.config_entries.async_update_entry(
                self.config_entry,
                data={**self.config_entry.data, **_names_from_input(user_input)},
            )
            return self.async_create_entry(data={})

        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                NAMES_SCHEMA, _form_values(self.config_entry.data)
            ),
        )
