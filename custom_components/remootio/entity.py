"""Base entity for Remootio integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import RemootioCoordinator


class RemootioEntity(CoordinatorEntity[RemootioCoordinator]):
    """Base entity."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: RemootioCoordinator, *, unique_suffix: str) -> None:
        super().__init__(coordinator)
        hello = coordinator.client.server_hello
        serial = hello.serial_number if hello else None

        self._attr_unique_id = f"{serial}_{unique_suffix}" if serial else unique_suffix

        model = hello.remootio_version if hello else None
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, serial)} if serial else {(DOMAIN, coordinator.client.host)},
            name=f"Remootio {serial}" if serial else "Remootio",
            manufacturer="Remootio",
            model=model,
        )

    @property
    def available(self) -> bool:
        return bool(self.coordinator.data and self.coordinator.data.get("connected"))
