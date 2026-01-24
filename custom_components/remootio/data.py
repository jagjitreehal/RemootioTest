"""Typed data for Remootio integration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, TypeAlias

from homeassistant.config_entries import ConfigEntry

if TYPE_CHECKING:
    from homeassistant.loader import Integration

    from .client import RemootioClient
    from .coordinator import RemootioCoordinator


@dataclass(slots=True)
class RemootioData:
    """Runtime data stored on the config entry."""

    client: RemootioClient
    coordinator: RemootioCoordinator
    integration: Integration


RemootioConfigEntry: TypeAlias = ConfigEntry[RemootioData]
