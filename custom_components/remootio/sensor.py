"""Sensor platform for Remootio."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .data import RemootioConfigEntry
from .entity import RemootioEntity


@dataclass(frozen=True, slots=True, kw_only=True)
class RemootioSensorDescription(SensorEntityDescription):
    """Describes a Remootio sensor.

    kw_only=True avoids dataclass init ordering issues with base description defaults.
    """

    value_fn: Callable[[dict[str, Any]], Any]


def _uptime_seconds(data: dict[str, Any]) -> int | None:
    t100ms = data.get("t100ms")
    if t100ms is None:
        return None
    try:
        return int(t100ms) // 10
    except Exception:  # noqa: BLE001
        return None


def _last_error_time(data: dict[str, Any]) -> datetime | None:
    ts = data.get("last_error_time")
    if not ts:
        return None
    try:
        return datetime.fromtimestamp(float(ts), tz=timezone.utc)
    except Exception:  # noqa: BLE001
        return None


def _open_duration(data: dict[str, Any]) -> int | None:
    value = data.get("open_duration_seconds")
    if value is None:
        return None
    try:
        return int(value)
    except Exception:  # noqa: BLE001
        return None


SENSORS: tuple[RemootioSensorDescription, ...] = (
    RemootioSensorDescription(
        key="state",
        translation_key="state",
        icon="mdi:gate",
        value_fn=lambda d: d.get("state"),
    ),
    RemootioSensorDescription(
        key="uptime",
        translation_key="uptime",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        value_fn=_uptime_seconds,
    ),
    RemootioSensorDescription(
        key="open_duration",
        translation_key="open_duration",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        value_fn=_open_duration,
    ),
    RemootioSensorDescription(
        key="last_event_type",
        translation_key="last_event_type",
        icon="mdi:bell-outline",
        value_fn=lambda d: (d.get("last_event") or {}).get("type"),
    ),
    RemootioSensorDescription(
        key="last_event_cnt",
        translation_key="last_event_cnt",
        icon="mdi:counter",
        value_fn=lambda d: d.get("last_event_cnt"),
    ),
    RemootioSensorDescription(
        key="last_error",
        translation_key="last_error",
        icon="mdi:alert-circle-outline",
        value_fn=lambda d: d.get("last_error"),
    ),
    RemootioSensorDescription(
        key="last_error_time",
        translation_key="last_error_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_last_error_time,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RemootioConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    async_add_entities([RemootioSensor(coordinator, description=d) for d in SENSORS])


class RemootioSensor(RemootioEntity, SensorEntity):
    """Remootio sensor."""

    entity_description: RemootioSensorDescription

    def __init__(self, coordinator, *, description: RemootioSensorDescription) -> None:
        super().__init__(coordinator, unique_suffix=f"sensor_{description.key}")
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        data = self.coordinator.data or {}
        return self.entity_description.value_fn(data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.key == "last_event_type":
            event = (self.coordinator.data or {}).get("last_event") or {}
            return {k: v for k, v in event.items() if k not in ("type",)}
        if self.entity_description.key == "state":
            resp = (self.coordinator.data or {}).get("last_response") or {}
            keys = ("id", "success", "errorCode", "relayTriggered")
            return {k: resp.get(k) for k in keys if k in resp}
        return None
