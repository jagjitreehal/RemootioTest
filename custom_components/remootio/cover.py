"""Cover platform for Remootio."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.components.cover import (
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback, async_get_current_platform

from .const import (
    DEFAULT_COVER_DEVICE_CLASS,
    OPTION_COVER_DEVICE_CLASS,
    OPTION_USE_TRIGGER_WHEN_NO_SENSOR,
    STATE_CLOSED,
    STATE_NO_SENSOR,
    STATE_OPEN,
)
from .data import RemootioConfigEntry
from .entity import RemootioEntity


def _map_device_class(value: str | None) -> CoverDeviceClass | None:
    """Map option string to CoverDeviceClass safely across HA versions."""
    v = (value or DEFAULT_COVER_DEVICE_CLASS).strip().lower()
    mapping = {
        "gate": getattr(CoverDeviceClass, "GATE", None),
        "garage": getattr(CoverDeviceClass, "GARAGE", None),
        "door": getattr(CoverDeviceClass, "DOOR", None),
    }
    return mapping.get(v) or getattr(CoverDeviceClass, "GARAGE", None)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RemootioConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    use_trigger_when_no_sensor = entry.options.get(OPTION_USE_TRIGGER_WHEN_NO_SENSOR, True)
    device_class_opt = entry.options.get(OPTION_COVER_DEVICE_CLASS, DEFAULT_COVER_DEVICE_CLASS)

    async_add_entities(
        [
            RemootioGateCover(
                coordinator,
                use_trigger_when_no_sensor=use_trigger_when_no_sensor,
                device_class_opt=device_class_opt,
            )
        ]
    )

    platform = async_get_current_platform()
    platform.async_register_entity_service(
        "trigger",
        {vol.Optional("duration"): vol.Coerce(int)},
        "async_trigger",
    )
    platform.async_register_entity_service(
        "trigger_secondary",
        {vol.Optional("duration"): vol.Coerce(int)},
        "async_trigger_secondary",
    )


class RemootioGateCover(RemootioEntity, CoverEntity):
    """Remootio as a cover entity."""

    _attr_supported_features = CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE | CoverEntityFeature.STOP

    def __init__(
        self,
        coordinator,
        *,
        use_trigger_when_no_sensor: bool,
        device_class_opt: str,
    ) -> None:
        super().__init__(coordinator, unique_suffix="gate_cover")
        self._attr_name = "Gate"
        self._use_trigger_when_no_sensor = bool(use_trigger_when_no_sensor)
        self._attr_device_class = _map_device_class(device_class_opt)

    @property
    def is_closed(self) -> bool | None:
        state = (self.coordinator.data or {}).get("state")
        if state == STATE_CLOSED:
            return True
        if state == STATE_OPEN:
            return False
        return None

    async def async_open_cover(self, **kwargs) -> None:
        state = (self.coordinator.data or {}).get("state")
        if state == STATE_NO_SENSOR and self._use_trigger_when_no_sensor:
            await self.coordinator.client.async_trigger()
        else:
            await self.coordinator.client.async_open()

    async def async_close_cover(self, **kwargs) -> None:
        state = (self.coordinator.data or {}).get("state")
        if state == STATE_NO_SENSOR and self._use_trigger_when_no_sensor:
            await self.coordinator.client.async_trigger()
        else:
            await self.coordinator.client.async_close()

    async def async_stop_cover(self, **kwargs) -> None:
        # Remootio doesn't have a dedicated STOP command; TRIGGER acts as toggle on most controllers.
        await self.coordinator.client.async_trigger()

    async def async_trigger(self, duration: int | None = None) -> None:
        await self.coordinator.client.async_trigger(duration=duration)

    async def async_trigger_secondary(self, duration: int | None = None) -> None:
        await self.coordinator.client.async_trigger_secondary(duration=duration)
