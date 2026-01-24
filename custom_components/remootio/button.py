"""Button platform for Remootio."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import OPTION_CREATE_SECONDARY_RELAY_BUTTON
from .data import RemootioConfigEntry
from .entity import RemootioEntity


@dataclass(frozen=True, slots=True, kw_only=True)
class RemootioButtonDescription(ButtonEntityDescription):
    """Describes a Remootio button action.

    kw_only=True avoids dataclass init ordering issues with base description defaults.
    """

    action: str


BUTTONS: tuple[RemootioButtonDescription, ...] = (
    RemootioButtonDescription(
        key="trigger",
        translation_key="trigger",
        icon="mdi:gesture-tap-button",
        action="trigger",
    ),
    RemootioButtonDescription(
        key="open",
        translation_key="open",
        icon="mdi:gate-open",
        action="open",
    ),
    RemootioButtonDescription(
        key="close",
        translation_key="close",
        icon="mdi:gate",
        action="close",
    ),
    RemootioButtonDescription(
        key="restart",
        translation_key="restart",
        icon="mdi:restart",
        action="restart",
    ),
    RemootioButtonDescription(
        key="query",
        translation_key="query",
        icon="mdi:refresh",
        action="query",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RemootioConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    entities: list[RemootioActionButton] = [
        RemootioActionButton(coordinator, description=d) for d in BUTTONS
    ]

    if entry.options.get(OPTION_CREATE_SECONDARY_RELAY_BUTTON, False):
        entities.append(
            RemootioActionButton(
                coordinator,
                description=RemootioButtonDescription(
                    key="trigger_secondary",
                    translation_key="trigger_secondary",
                    icon="mdi:gesture-double-tap",
                    action="trigger_secondary",
                ),
            )
        )

    async_add_entities(entities)


class RemootioActionButton(RemootioEntity, ButtonEntity):
    """A button that maps directly to a Remootio action."""

    entity_description: RemootioButtonDescription

    def __init__(self, coordinator, *, description: RemootioButtonDescription) -> None:
        super().__init__(coordinator, unique_suffix=f"button_{description.key}")
        self.entity_description = description

    async def async_press(self) -> None:
        action = self.entity_description.action
        client = self.coordinator.client

        if action == "trigger":
            await client.async_trigger()
        elif action == "trigger_secondary":
            await client.async_trigger_secondary()
        elif action == "open":
            await client.async_open()
        elif action == "close":
            await client.async_close()
        elif action == "restart":
            await client.async_restart()
        elif action == "query":
            await client.async_query()
        else:
            raise ValueError(f"Unknown action: {action}")
