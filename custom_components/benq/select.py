"""Select platform for the BenQ projector integration: picture settings."""

from dataclasses import dataclass
from typing import override

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import (
    ITEM_ASPECT,
    ITEM_COLOR_TEMP,
    ITEM_LAMP_MODE,
    ITEM_PICTURE_MODE,
    BenQConfigEntry,
    BenQCoordinator,
)
from .entity import BenQSettingEntity, benq_command

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class BenQSelectEntityDescription(SelectEntityDescription):
    """A projector setting with a fixed set of values."""

    # Option -> value to send.
    option_to_value: dict[str, str]
    # Upper-case values the projector may report for an option, besides the
    # one that is sent.
    aliases: dict[str, str]


SELECTS: tuple[BenQSelectEntityDescription, ...] = (
    BenQSelectEntityDescription(
        key=ITEM_PICTURE_MODE,
        translation_key="picture_mode",
        option_to_value={
            "dynamic": "dynamic",
            "standard": "std",
            "cinema": "cine",
            "user_1": "user1",
            "user_2": "user2",
        },
        aliases={"STANDARD": "standard", "CINEMA": "cinema"},
    ),
    BenQSelectEntityDescription(
        key=ITEM_LAMP_MODE,
        translation_key="lamp_mode",
        entity_category=EntityCategory.CONFIG,
        option_to_value={"normal": "lnor", "eco": "eco", "smart_eco": "seco"},
        aliases={"NORMAL": "normal", "SMARTECO": "smart_eco"},
    ),
    BenQSelectEntityDescription(
        key=ITEM_ASPECT,
        translation_key="aspect_ratio",
        option_to_value={
            "auto": "AUTO",
            "real": "REAL",
            "ratio_4_3": "4:3",
            "wide": "WIDE",
            "anamorphic": "ANAM",
            "letterbox": "LBOX",
        },
        aliases={"16:9": "wide"},
    ),
    BenQSelectEntityDescription(
        key=ITEM_COLOR_TEMP,
        translation_key="color_temperature",
        option_to_value={"warm": "warm", "normal": "normal", "cool": "cool"},
        aliases={},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BenQConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the picture setting selects."""
    async_add_entities(
        BenQSelect(entry.runtime_data, description) for description in SELECTS
    )


class BenQSelect(BenQSettingEntity, SelectEntity):
    """A picture setting of the projector."""

    entity_description: BenQSelectEntityDescription

    def __init__(
        self, coordinator: BenQCoordinator, description: BenQSelectEntityDescription
    ) -> None:
        """Initialize the select."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._item = description.key
        self._attr_options = list(description.option_to_value)
        self._value_to_option = {
            value.upper(): option
            for option, value in description.option_to_value.items()
        } | description.aliases

    @property
    @override
    def current_option(self) -> str | None:
        """Return the current setting; None for one not offered (e.g. 3D, ISF)."""
        if (value := self._value(self._item)) is None:
            return None
        return self._value_to_option.get(value)

    @override
    @benq_command
    async def async_select_option(self, option: str) -> None:
        """Change the setting."""
        reply = await self.coordinator.projector.async_command(
            self._item, self.entity_description.option_to_value[option]
        )
        self.coordinator.async_set_value(self._item, reply)
        if self._item == ITEM_PICTURE_MODE:
            # Color temperature is stored per picture mode; re-read it now.
            await self.coordinator.async_request_refresh()
