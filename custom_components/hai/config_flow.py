"""Config flow for the HAI Omni integration."""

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
from homeassistant.const import CONF_DEVICE_CLASS, CONF_HOST, CONF_NAME, Platform
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er, selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    HaiProxyClient,
    HaiProxyError,
    HaiProxyNotFoundError,
    base_url_from_host,
)
from .const import (
    CONF_UNIT_ID,
    CONF_UNIT_TYPE,
    CONF_ZONE_ID,
    DOMAIN,
    MAX_ID,
    MIN_ID,
    SUBENTRY_TYPE_UNIT,
    SUBENTRY_TYPE_ZONE,
    UNIT_TYPE_SWITCH,
    UNIT_TYPES,
)

_LOGGER = logging.getLogger(__name__)

HOST_SCHEMA = probatio.Schema({probatio.Required(CONF_HOST): selector.TextSelector()})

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


class HaiConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up a hai-proxy host."""

    VERSION = 1

    @classmethod
    @callback
    @override
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return the subentry types: Omni units and zones."""
        return {
            SUBENTRY_TYPE_UNIT: UnitSubentryFlow,
            SUBENTRY_TYPE_ZONE: ZoneSubentryFlow,
        }

    async def _async_validate_host(self, host: str) -> str | None:
        """Return an error key, or None if hai-proxy answers at host."""
        client = HaiProxyClient(async_get_clientsession(self.hass), host)
        try:
            # Unit 1 need not exist: a 404 from hai-proxy still proves it is reachable.
            await client.get_unit(1)
        except HaiProxyNotFoundError:
            return None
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
        """Ask for the hai-proxy host."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            if self._entry_for_host(host):
                return self.async_abort(reason="already_configured")
            if not (error := await self._async_validate_host(host)):
                return self.async_create_entry(
                    title=f"HAI Omni ({host})", data={CONF_HOST: host}
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(HOST_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the hai-proxy host."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            other = self._entry_for_host(host)
            if other and other.entry_id != entry.entry_id:
                return self.async_abort(reason="already_configured")
            if not (error := await self._async_validate_host(host)):
                # The update listener reloads the entry.
                return self.async_update_and_abort(
                    entry, data_updates={CONF_HOST: host}
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                HOST_SCHEMA, user_input or entry.data
            ),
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
        return HaiProxyClient(
            async_get_clientsession(self.hass), self._get_entry().data[CONF_HOST]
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
