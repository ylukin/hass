"""Config flow for the BenQ projector integration."""

import contextlib
import logging
from typing import Any

import probatio

from homeassistant.config_entries import ConfigEntryState, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.helpers import selector

from .api import BenQBlockedError, BenQError, BenQProjector, BenQTimeoutError
from .const import DEFAULT_NAME, DEFAULT_PORT, DOMAIN

_LOGGER = logging.getLogger(__name__)

DATA_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): selector.TextSelector(),
        probatio.Required(CONF_PORT, default=DEFAULT_PORT): probatio.Port(),
    }
)


async def _async_validate(host: str, port: int) -> tuple[str | None, str | None]:
    """Return (error key, model name), asking the projector for its power state.

    The gateway accepts one connection per serial port, so this only works
    while no config entry is connected to the same port.
    """
    projector = BenQProjector(host, port)
    try:
        # "Block item" while warming up or cooling down is still an answer.
        with contextlib.suppress(BenQBlockedError):
            await projector.async_query("pow")
        try:
            model: str | None = await projector.async_query("modelname")
        except BenQError:
            model = None
    except BenQError as err:
        _LOGGER.debug("Validating %s:%s failed: %s", host, port, err)
        if isinstance(err, BenQTimeoutError):
            return "no_response", None
        return "cannot_connect", None
    except Exception:
        _LOGGER.exception("Unexpected error validating %s:%s", host, port)
        return "unknown", None
    finally:
        await projector.async_close()
    return None, model


class BenQConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up a BenQ projector on a GC-100 serial port."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the gateway's address and serial port."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = user_input[CONF_PORT]
            self._async_abort_entries_match({CONF_HOST: host, CONF_PORT: port})
            error, model = await _async_validate(host, port)
            if error is None:
                return self.async_create_entry(
                    title=f"BenQ {model}" if model else DEFAULT_NAME,
                    data={CONF_HOST: host, CONF_PORT: port},
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(DATA_SCHEMA, user_input),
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
                error, _ = await _async_validate(host, port)
            if error is None:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_HOST: host, CONF_PORT: port}
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                DATA_SCHEMA, user_input or entry.data
            ),
            errors=errors,
        )
