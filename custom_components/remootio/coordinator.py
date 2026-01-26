"""Coordinator for Remootio integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import RemootioAuthenticationError, RemootioClient, RemootioCommunicationError
from .const import DEFAULT_POLL_INTERVAL, DOMAIN, LOGGER


class RemootioCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """DataUpdateCoordinator for Remootio.

    Primary updates are push-based; polling is used as a safety net.
    """

    def __init__(
        self,
        hass,
        client: RemootioClient,
        *,
        poll_interval: int = DEFAULT_POLL_INTERVAL,
    ) -> None:
        super().__init__(
            hass=hass,
            logger=LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=max(15, int(poll_interval))),
        )
        self.client = client
        self.client.set_update_callback(self.async_set_updated_data)

    async def async_start(self) -> None:
        """Start the client without blocking HA setup on a ready session."""
        await self.client.async_start()
        # Publish an initial snapshot so platforms can load entities immediately.
        # Entities will show unavailable until the websocket session becomes ready.
        self.async_set_updated_data(self.client.as_dict())

    async def async_stop(self) -> None:
        await self.client.async_stop()

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch data from the device (QUERY) as a fallback safety net."""
        try:
            await self.client.async_ensure_running()
            if not self.client.connected:
                await self.client.async_request_reconnect(reason="poll update while disconnected")
            # Don't fail coordinator updates just because we're still connecting.
            try:
                await self.client.async_wait_ready(timeout=5)
            except RemootioCommunicationError:
                return self.client.as_dict()

            await self.client.async_query()
            return self.client.as_dict()

        except RemootioAuthenticationError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except RemootioCommunicationError as err:
            raise UpdateFailed(str(err)) from err
        except Exception as err:  # noqa: BLE001
            raise UpdateFailed(f"Unexpected error: {err}") from err
