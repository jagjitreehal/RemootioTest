"""Diagnostics support for Remootio."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .data import RemootioConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: RemootioConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    data = entry.runtime_data.coordinator.data or {}

    # Never include keys/secrets.
    return {
        "entry": {
            "title": entry.title,
            "host": entry.data.get("host"),
            "port": entry.data.get("port"),
            "serial": entry.data.get("serial"),
            "remootio_model": entry.data.get("remootio_model"),
            "options": dict(entry.options),
        },
        "device": {
            "connected": data.get("connected"),
            "authenticated": data.get("authenticated"),
            "state": data.get("state"),
            "t100ms": data.get("t100ms"),
            "relay_triggered": data.get("relay_triggered"),
            "last_event": data.get("last_event"),
            "last_event_cnt": data.get("last_event_cnt"),
            "last_response": data.get("last_response"),
            "last_error": data.get("last_error"),
            "last_error_time": data.get("last_error_time"),
            "server_hello": data.get("server_hello"),
        },
    }
