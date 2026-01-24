"""Binary sensor platform for Remootio."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .data import RemootioConfigEntry
from .entity import RemootioEntity


@dataclass(frozen=True, slots=True, kw_only=True)
class RemootioBinarySensorDescription(BinarySensorEntityDescription):
    """Describes a Remootio binary sensor.

    kw_only=True avoids dataclass init ordering issues with base description defaults.
    """

    value_fn: Callable[[dict[str, Any]], bool | None]


BINARY_SENSORS: tuple[RemootioBinarySensorDescription, ...] = (
    RemootioBinarySensorDescription(
        key="connected",
        translation_key="connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=lambda d: bool(d.get("connected")),
    ),
    RemootioBinarySensorDescription(
        key="relay_triggered",
        translation_key="relay_triggered",
        icon="mdi:flash",
        value_fn=lambda d: d.get("relay_triggered"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RemootioConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    async_add_entities([RemootioBinarySensor(coordinator, description=d) for d in BINARY_SENSORS])


class RemootioBinarySensor(RemootioEntity, BinarySensorEntity):
    """Remootio binary sensor."""

    entity_description: RemootioBinarySensorDescription

    def __init__(self, coordinator, *, description: RemootioBinarySensorDescription) -> None:
        super().__init__(coordinator, unique_suffix=f"binary_{description.key}")
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data or {}
        return self.entity_description.value_fn(data)
