"""Config flow for Remootio integration."""

from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_NAME
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import (
    RemootioAuthenticationError,
    RemootioClient,
    RemootioCommunicationError,
)
from .const import (
    CONF_API_AUTH_KEY,
    CONF_API_SECRET_KEY,
    CONF_HOST,
    CONF_PORT,
    CONF_REMOOTIO_MODEL,
    CONF_SERIAL,
    DEFAULT_COVER_DEVICE_CLASS,
    DEFAULT_PING_INTERVAL,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_PORT,
    DOMAIN,
    OPTION_COVER_DEVICE_CLASS,
    OPTION_CREATE_SECONDARY_RELAY_BUTTON,
    OPTION_OPEN_TOO_LONG_MINUTES,
    OPTION_PING_INTERVAL,
    OPTION_POLL_INTERVAL,
    OPTION_USE_TRIGGER_WHEN_NO_SENSOR,
    VALID_COVER_DEVICE_CLASSES,
)


class RemootioConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Remootio."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovered_host: str | None = None
        self._discovered_port: int | None = None
        self._discovered_serial: str | None = None

    async def async_step_zeroconf(self, discovery_info) -> config_entries.ConfigFlowResult:
        """Handle Zeroconf discovery."""
        self._discovered_host = discovery_info.host
        self._discovered_port = discovery_info.port or DEFAULT_PORT

        # Remootio advertises the serial number as the instance name (commonly).
        serial = (discovery_info.name or "").split(".")[0] or None
        self._discovered_serial = serial

        if serial:
            await self.async_set_unique_id(serial)
            self._abort_if_unique_id_configured(
                updates={CONF_HOST: self._discovered_host, CONF_PORT: self._discovered_port},
            )

        return await self.async_step_user()

    async def async_step_user(self, user_input: dict | None = None) -> config_entries.ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        defaults = {
            CONF_HOST: self._discovered_host or "",
            CONF_PORT: self._discovered_port or DEFAULT_PORT,
        }

        if user_input is not None:
            host = user_input[CONF_HOST]
            port = user_input[CONF_PORT]
            auth_key = user_input[CONF_API_AUTH_KEY]
            secret_key = user_input[CONF_API_SECRET_KEY]
            name = user_input.get(CONF_NAME)

            try:
                session = async_get_clientsession(self.hass)
                hello, _query_resp = await RemootioClient.async_test_connection(
                    session=session,
                    host=host,
                    port=int(port),
                    api_auth_key_hex=auth_key,
                    api_secret_key_hex=secret_key,
                )
                serial = hello.serial_number
                model = hello.remootio_version

                await self.async_set_unique_id(serial)
                self._abort_if_unique_id_configured()

                title = name or f"Remootio {serial}"

                data = {
                    CONF_HOST: host,
                    CONF_PORT: int(port),
                    CONF_API_AUTH_KEY: auth_key,
                    CONF_API_SECRET_KEY: secret_key,
                    CONF_SERIAL: serial,
                    CONF_REMOOTIO_MODEL: model,
                }

                return self.async_create_entry(title=title, data=data)

            except ValueError:
                errors["base"] = "invalid_key_format"
            except RemootioAuthenticationError:
                errors["base"] = "auth"
            except RemootioCommunicationError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                errors["base"] = "unknown"

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=defaults[CONF_HOST]): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT)
                ),
                vol.Required(CONF_PORT, default=defaults[CONF_PORT]): selector.NumberSelector(
                    selector.NumberSelectorConfig(min=1, max=65535, mode=selector.NumberSelectorMode.BOX)
                ),
                vol.Required(CONF_API_AUTH_KEY): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
                vol.Required(CONF_API_SECRET_KEY): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
                vol.Optional(CONF_NAME): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT)
                ),
            }
        )

        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> config_entries.OptionsFlow:
        return RemootioOptionsFlowHandler(config_entry)


class RemootioOptionsFlowHandler(config_entries.OptionsFlow):
    """Handle Remootio options."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._config_entry = config_entry

    async def async_step_init(self, user_input: dict | None = None) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        options = self._config_entry.options

        schema = vol.Schema(
            {
                vol.Optional(
                    OPTION_COVER_DEVICE_CLASS,
                    default=options.get(OPTION_COVER_DEVICE_CLASS, DEFAULT_COVER_DEVICE_CLASS),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=VALID_COVER_DEVICE_CLASSES,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(
                    OPTION_USE_TRIGGER_WHEN_NO_SENSOR,
                    default=options.get(OPTION_USE_TRIGGER_WHEN_NO_SENSOR, True),
                ): selector.BooleanSelector(),
                vol.Optional(
                    OPTION_CREATE_SECONDARY_RELAY_BUTTON,
                    default=options.get(OPTION_CREATE_SECONDARY_RELAY_BUTTON, False),
                ): selector.BooleanSelector(),
                vol.Optional(
                    OPTION_PING_INTERVAL,
                    default=options.get(OPTION_PING_INTERVAL, DEFAULT_PING_INTERVAL),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(min=15, max=300, mode=selector.NumberSelectorMode.BOX)
                ),
                vol.Optional(
                    OPTION_POLL_INTERVAL,
                    default=options.get(OPTION_POLL_INTERVAL, DEFAULT_POLL_INTERVAL),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(min=15, max=600, mode=selector.NumberSelectorMode.BOX)
                ),
                vol.Optional(
                    OPTION_OPEN_TOO_LONG_MINUTES,
                    default=options.get(OPTION_OPEN_TOO_LONG_MINUTES, 0),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(min=0, max=1440, mode=selector.NumberSelectorMode.BOX)
                ),
            }
        )

        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
