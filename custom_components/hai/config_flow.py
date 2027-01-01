"""Config flow for the HAI Omni integration."""

from collections.abc import Mapping
import logging
from types import MappingProxyType
from typing import Any, override

import probatio

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentry,
    ConfigSubentryData,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import (
    CONF_API_KEY,
    CONF_DEVICE_CLASS,
    CONF_HOST,
    CONF_NAME,
    Platform,
)
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er, selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    HaiProxyAuthError,
    HaiProxyClient,
    HaiProxyError,
    HaiProxyNotFoundError,
    base_url_from_host,
)
from .const import (
    CONF_SENSOR_TYPE,
    CONF_UNIT_ID,
    CONF_UNIT_TYPE,
    CONF_ZONE_ID,
    DOMAIN,
    MAX_ID,
    MIN_ID,
    SENSOR_TYPE_TEMPERATURE,
    SENSOR_TYPES,
    SUBENTRY_TYPE_SENSOR,
    SUBENTRY_TYPE_UNIT,
    SUBENTRY_TYPE_ZONE,
    UNIT_TYPE_SWITCH,
    UNIT_TYPES,
)

_LOGGER = logging.getLogger(__name__)

API_KEY_SELECTOR = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)
USER_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): selector.TextSelector(),
        probatio.Required(probatio.Secret(CONF_API_KEY)): API_KEY_SELECTOR,
    }
)
RECONFIGURE_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): selector.TextSelector(),
        # Left empty, the current key is kept.
        probatio.Optional(probatio.Secret(CONF_API_KEY)): API_KEY_SELECTOR,
    }
)
REAUTH_SCHEMA = probatio.Schema(
    {probatio.Required(probatio.Secret(CONF_API_KEY)): API_KEY_SELECTOR}
)


def _without_api_key(data: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Return form values to suggest again, never including the API key."""
    if data is None:
        return None
    return {key: value for key, value in data.items() if key != CONF_API_KEY}


NUMBER_SELECTOR = selector.NumberSelector(
    selector.NumberSelectorConfig(
        min=MIN_ID, max=MAX_ID, step=1, mode=selector.NumberSelectorMode.BOX
    )
)
UNIT_TYPE_SELECTOR = selector.SelectSelector(
    selector.SelectSelectorConfig(
        options=UNIT_TYPES,
        mode=selector.SelectSelectorMode.LIST,
        translation_key=CONF_UNIT_TYPE,
    )
)
DEVICE_CLASS_SELECTOR = selector.SelectSelector(
    selector.SelectSelectorConfig(
        options=sorted(cls.value for cls in BinarySensorDeviceClass),
        mode=selector.SelectSelectorMode.DROPDOWN,
        translation_key=CONF_DEVICE_CLASS,
    )
)

UNIT_OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Optional(CONF_NAME): selector.TextSelector(),
        probatio.Required(CONF_UNIT_TYPE): UNIT_TYPE_SELECTOR,
    }
)
SENSOR_TYPE_SELECTOR = selector.SelectSelector(
    selector.SelectSelectorConfig(
        options=SENSOR_TYPES,
        mode=selector.SelectSelectorMode.LIST,
        translation_key=CONF_SENSOR_TYPE,
    )
)
SENSOR_OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Optional(CONF_NAME): selector.TextSelector(),
        probatio.Required(
            CONF_SENSOR_TYPE, default=SENSOR_TYPE_TEMPERATURE
        ): SENSOR_TYPE_SELECTOR,
    }
)
ZONE_OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Optional(CONF_NAME): selector.TextSelector(),
        probatio.Optional(CONF_DEVICE_CLASS): DEVICE_CLASS_SELECTOR,
    }
)


def _unit_subentry(unit_id: int, name: str, unit_type: str) -> ConfigSubentryData:
    return {
        "subentry_type": SUBENTRY_TYPE_UNIT,
        "unique_id": f"{SUBENTRY_TYPE_UNIT}_{unit_id}",
        "title": name,
        "data": {CONF_UNIT_ID: unit_id, CONF_UNIT_TYPE: unit_type},
    }


def _zone_subentry(
    zone_id: int, name: str, device_class: str | None
) -> ConfigSubentryData:
    data: dict[str, Any] = {CONF_ZONE_ID: zone_id}
    if device_class:
        data[CONF_DEVICE_CLASS] = device_class
    return {
        "subentry_type": SUBENTRY_TYPE_ZONE,
        "unique_id": f"{SUBENTRY_TYPE_ZONE}_{zone_id}",
        "title": name,
        "data": data,
    }


def _sensor_subentry(zone_id: int, name: str, sensor_type: str) -> ConfigSubentryData:
    return {
        "subentry_type": SUBENTRY_TYPE_SENSOR,
        "unique_id": f"{SUBENTRY_TYPE_SENSOR}_{zone_id}",
        "title": name,
        "data": {CONF_ZONE_ID: zone_id, CONF_SENSOR_TYPE: sensor_type},
    }


class HaiConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up a hai-proxy host."""

    VERSION = 1

    @classmethod
    @callback
    @override
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return the subentry types: Omni units, zones and sensors."""
        return {
            SUBENTRY_TYPE_UNIT: UnitSubentryFlow,
            SUBENTRY_TYPE_ZONE: ZoneSubentryFlow,
            SUBENTRY_TYPE_SENSOR: SensorSubentryFlow,
        }

    async def _async_validate(self, host: str, api_key: str) -> str | None:
        """Return an error key, or None if hai-proxy answers at host and accepts the key."""
        client = HaiProxyClient(async_get_clientsession(self.hass), host, api_key)
        try:
            # Unit 1 need not exist: hai-proxy checks the key before it looks up
            # the unit, so a 404 still proves it is reachable and the key is valid.
            await client.get_unit(1)
        except HaiProxyNotFoundError:
            return None
        except HaiProxyAuthError:
            return "invalid_auth"
        except HaiProxyError:
            return "cannot_connect"
        except Exception:
            _LOGGER.exception("Unexpected error validating %s", host)
            return "unknown"
        return None

    def _entry_for_host(self, host: str) -> ConfigEntry | None:
        url = base_url_from_host(host)
        for entry in self._async_current_entries(include_ignore=False):
            if base_url_from_host(entry.data[CONF_HOST]) == url:
                return entry
        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the hai-proxy host and API key."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            api_key = user_input[CONF_API_KEY].strip()
            if self._entry_for_host(host):
                return self.async_abort(reason="already_configured")
            if not (error := await self._async_validate(host, api_key)):
                return self.async_create_entry(
                    title=f"HAI Omni ({host})",
                    data={CONF_HOST: host, CONF_API_KEY: api_key},
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                USER_SCHEMA, _without_api_key(user_input)
            ),
            errors=errors,
        )

    def _async_update_and_reload(
        self, entry: ConfigEntry, data_updates: dict[str, Any]
    ) -> ConfigFlowResult:
        """Update the entry and make sure it is reloaded."""
        if entry.update_listeners:
            # Loaded: the update listener reloads the entry.
            return self.async_update_and_abort(entry, data_updates=data_updates)
        # Setup failed, so the listener is gone; e.g. waiting for a new API key.
        return self.async_update_reload_and_abort(entry, data_updates=data_updates)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the hai-proxy host or API key."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            api_key = (user_input.get(CONF_API_KEY) or "").strip() or entry.data.get(
                CONF_API_KEY, ""
            )
            other = self._entry_for_host(host)
            if other and other.entry_id != entry.entry_id:
                return self.async_abort(reason="already_configured")
            if not (error := await self._async_validate(host, api_key)):
                return self._async_update_and_reload(
                    entry, {CONF_HOST: host, CONF_API_KEY: api_key}
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                RECONFIGURE_SCHEMA, _without_api_key(user_input or entry.data)
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Ask for a new API key after hai-proxy rejected the current one."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Validate and store the new API key."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            api_key = user_input[CONF_API_KEY].strip()
            if not (
                error := await self._async_validate(entry.data[CONF_HOST], api_key)
            ):
                return self._async_update_and_reload(entry, {CONF_API_KEY: api_key})
            errors["base"] = error

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=REAUTH_SCHEMA,
            description_placeholders={"host": entry.data[CONF_HOST]},
            errors=errors,
        )

    async def async_step_import(self, import_data: dict[str, Any]) -> ConfigFlowResult:
        """Import one platform of the legacy YAML; platforms are imported one at a time."""
        host = import_data[CONF_HOST].strip()
        subentries = [
            _unit_subentry(
                int(unit[CONF_UNIT_ID]), unit[CONF_NAME], unit[CONF_UNIT_TYPE]
            )
            for unit in import_data["units"]
        ] + [
            _zone_subentry(
                int(zone[CONF_ZONE_ID]), zone[CONF_NAME], zone.get(CONF_DEVICE_CLASS)
            )
            for zone in import_data["zones"]
        ]

        if (entry := self._entry_for_host(host)) is None:
            return self.async_create_entry(
                title=f"HAI Omni ({host})",
                data={CONF_HOST: host},
                subentries=subentries,
            )

        existing = {sub.unique_id for sub in entry.subentries.values()}
        for sub in subentries:
            if sub["unique_id"] in existing:
                continue
            self.hass.config_entries.async_add_subentry(
                entry,
                ConfigSubentry(
                    subentry_type=sub["subentry_type"],
                    unique_id=sub["unique_id"],
                    title=sub["title"],
                    data=MappingProxyType(dict(sub["data"])),
                ),
            )
        return self.async_abort(reason="already_configured")


class _HaiSubentryFlow(ConfigSubentryFlow):
    """Shared logic for unit and zone subentries."""

    def _client(self) -> HaiProxyClient:
        entry = self._get_entry()
        return HaiProxyClient(
            async_get_clientsession(self.hass),
            entry.data[CONF_HOST],
            entry.data.get(CONF_API_KEY),
        )

    def _is_configured(self, unique_id: str) -> bool:
        return any(
            sub.unique_id == unique_id for sub in self._get_entry().subentries.values()
        )


class UnitSubentryFlow(_HaiSubentryFlow):
    """Add or change an Omni unit."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a unit."""
        errors: dict[str, str] = {}
        if user_input is not None:
            unit_id = int(user_input[CONF_UNIT_ID])
            unique_id = f"{SUBENTRY_TYPE_UNIT}_{unit_id}"
            panel_name: str | None = None
            if self._is_configured(unique_id):
                errors[CONF_UNIT_ID] = "already_configured"
            else:
                try:
                    panel_name = (await self._client().get_unit(unit_id)).name
                except HaiProxyNotFoundError:
                    errors[CONF_UNIT_ID] = "unit_not_found"
                except HaiProxyAuthError:
                    errors["base"] = "invalid_auth"
                except HaiProxyError:
                    errors["base"] = "cannot_connect"
            if not errors:
                name = (user_input.get(CONF_NAME) or "").strip() or panel_name
                sub = _unit_subentry(
                    unit_id, name or f"Unit {unit_id}", user_input[CONF_UNIT_TYPE]
                )
                return self.async_create_entry(
                    title=sub["title"], data=sub["data"], unique_id=sub["unique_id"]
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(
                    {probatio.Required(CONF_UNIT_ID): NUMBER_SELECTOR}
                ).extend(UNIT_OPTIONS_SCHEMA.schema),
                user_input,
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Rename a unit or change its type."""
        entry = self._get_entry()
        subentry = self._get_reconfigure_subentry()
        unit_id = int(subentry.data[CONF_UNIT_ID])

        if user_input is not None:
            old_type = subentry.data[CONF_UNIT_TYPE]
            new_type = user_input[CONF_UNIT_TYPE]
            if (old_type == UNIT_TYPE_SWITCH) != (new_type == UNIT_TYPE_SWITCH):
                # The unit moves between the light and switch platforms.
                old_domain = (
                    Platform.SWITCH if old_type == UNIT_TYPE_SWITCH else Platform.LIGHT
                )
                ent_reg = er.async_get(self.hass)
                if entity_id := ent_reg.async_get_entity_id(
                    old_domain, DOMAIN, f"{entry.entry_id}_unit_{unit_id}"
                ):
                    ent_reg.async_remove(entity_id)
            # The update listener reloads the entry.
            return self.async_update_and_abort(
                entry,
                subentry,
                title=(user_input.get(CONF_NAME) or "").strip() or subentry.title,
                data_updates={CONF_UNIT_TYPE: new_type},
            )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                UNIT_OPTIONS_SCHEMA,
                {
                    CONF_NAME: subentry.title,
                    CONF_UNIT_TYPE: subentry.data[CONF_UNIT_TYPE],
                },
            ),
            description_placeholders={"unit_id": str(unit_id)},
        )


class ZoneSubentryFlow(_HaiSubentryFlow):
    """Add or change an Omni zone."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a zone."""
        errors: dict[str, str] = {}
        if user_input is not None:
            zone_id = int(user_input[CONF_ZONE_ID])
            unique_id = f"{SUBENTRY_TYPE_ZONE}_{zone_id}"
            panel_name: str | None = None
            if self._is_configured(unique_id):
                errors[CONF_ZONE_ID] = "already_configured"
            else:
                try:
                    panel_name = (await self._client().get_zone(zone_id)).name
                except HaiProxyNotFoundError:
                    errors[CONF_ZONE_ID] = "zone_not_found"
                except HaiProxyAuthError:
                    errors["base"] = "invalid_auth"
                except HaiProxyError:
                    errors["base"] = "cannot_connect"
            if not errors:
                name = (user_input.get(CONF_NAME) or "").strip() or panel_name
                sub = _zone_subentry(
                    zone_id,
                    name or f"Zone {zone_id}",
                    user_input.get(CONF_DEVICE_CLASS),
                )
                return self.async_create_entry(
                    title=sub["title"], data=sub["data"], unique_id=sub["unique_id"]
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(
                    {probatio.Required(CONF_ZONE_ID): NUMBER_SELECTOR}
                ).extend(ZONE_OPTIONS_SCHEMA.schema),
                user_input,
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Rename a zone or change its device class."""
        entry = self._get_entry()
        subentry = self._get_reconfigure_subentry()

        if user_input is not None:
            data = {CONF_ZONE_ID: subentry.data[CONF_ZONE_ID]}
            if device_class := user_input.get(CONF_DEVICE_CLASS):
                data[CONF_DEVICE_CLASS] = device_class
            # The update listener reloads the entry.
            return self.async_update_and_abort(
                entry,
                subentry,
                title=(user_input.get(CONF_NAME) or "").strip() or subentry.title,
                data=data,
            )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                ZONE_OPTIONS_SCHEMA,
                {CONF_NAME: subentry.title, **subentry.data},
            ),
            description_placeholders={"zone_id": str(subentry.data[CONF_ZONE_ID])},
        )


class SensorSubentryFlow(_HaiSubentryFlow):
    """Add or change an Omni temperature or humidity sensor."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a sensor."""
        errors: dict[str, str] = {}
        if user_input is not None:
            zone_id = int(user_input[CONF_ZONE_ID])
            unique_id = f"{SUBENTRY_TYPE_SENSOR}_{zone_id}"
            panel_name: str | None = None
            if self._is_configured(unique_id):
                errors[CONF_ZONE_ID] = "already_configured"
            else:
                try:
                    panel_name = (await self._client().get_temperature(zone_id)).name
                except HaiProxyNotFoundError:
                    errors[CONF_ZONE_ID] = "sensor_not_found"
                except HaiProxyAuthError:
                    errors["base"] = "invalid_auth"
                except HaiProxyError:
                    errors["base"] = "cannot_connect"
            if not errors:
                name = (user_input.get(CONF_NAME) or "").strip() or panel_name
                sub = _sensor_subentry(
                    zone_id, name or f"Zone {zone_id}", user_input[CONF_SENSOR_TYPE]
                )
                return self.async_create_entry(
                    title=sub["title"], data=sub["data"], unique_id=sub["unique_id"]
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(
                    {probatio.Required(CONF_ZONE_ID): NUMBER_SELECTOR}
                ).extend(SENSOR_OPTIONS_SCHEMA.schema),
                user_input,
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Rename a sensor or change what it measures."""
        entry = self._get_entry()
        subentry = self._get_reconfigure_subentry()

        if user_input is not None:
            # The update listener reloads the entry.
            return self.async_update_and_abort(
                entry,
                subentry,
                title=(user_input.get(CONF_NAME) or "").strip() or subentry.title,
                data_updates={CONF_SENSOR_TYPE: user_input[CONF_SENSOR_TYPE]},
            )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                SENSOR_OPTIONS_SCHEMA,
                {CONF_NAME: subentry.title, **subentry.data},
            ),
            description_placeholders={"zone_id": str(subentry.data[CONF_ZONE_ID])},
        )
