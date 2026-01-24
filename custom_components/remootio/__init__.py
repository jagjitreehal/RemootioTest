"""Remootio Gate opener integration."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.const import Platform
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.loader import async_get_loaded_integration

from .client import RemootioClient
from .const import (
    CONF_API_AUTH_KEY,
    CONF_API_SECRET_KEY,
    CONF_HOST,
    CONF_PORT,
    DEFAULT_PING_INTERVAL,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
    OPTION_PING_INTERVAL,
    OPTION_POLL_INTERVAL,
)
from .coordinator import RemootioCoordinator
from .data import RemootioData

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .data import RemootioConfigEntry

PLATFORMS: list[Platform] = [
    Platform.COVER,
    Platform.BUTTON,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
]


async def async_setup_entry(hass: HomeAssistant, entry: RemootioConfigEntry) -> bool:
    """Set up Remootio from a config entry."""
    session = async_get_clientsession(hass)

    ping_interval = entry.options.get(OPTION_PING_INTERVAL, DEFAULT_PING_INTERVAL)
    poll_interval = entry.options.get(OPTION_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)

    client = RemootioClient(
        session=session,
        host=entry.data[CONF_HOST],
        port=entry.data[CONF_PORT],
        api_auth_key_hex=entry.data[CONF_API_AUTH_KEY],
        api_secret_key_hex=entry.data[CONF_API_SECRET_KEY],
        ping_interval=int(ping_interval),
    )
    coordinator = RemootioCoordinator(hass, client, poll_interval=int(poll_interval))

    entry.runtime_data = RemootioData(
        client=client,
        coordinator=coordinator,
        integration=async_get_loaded_integration(hass, entry.domain),
    )

    await coordinator.async_start()
    await coordinator.async_config_entry_first_refresh()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))

    return True


async def async_unload_entry(hass: HomeAssistant, entry: RemootioConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok and entry.runtime_data:
        await entry.runtime_data.coordinator.async_stop()
    return unload_ok


async def async_reload_entry(hass: HomeAssistant, entry: RemootioConfigEntry) -> None:
    """Reload config entry."""
    await hass.config_entries.async_reload(entry.entry_id)
