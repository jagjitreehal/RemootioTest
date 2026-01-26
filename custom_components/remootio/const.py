"""Constants for Remootio integration."""

from __future__ import annotations

from logging import Logger, getLogger

LOGGER: Logger = getLogger(__package__)

DOMAIN = "remootio"

CONF_HOST = "host"
CONF_PORT = "port"
CONF_API_AUTH_KEY = "api_auth_key"
CONF_API_SECRET_KEY = "api_secret_key"
CONF_SERIAL = "serial"
CONF_REMOOTIO_MODEL = "remootio_model"

DEFAULT_PORT = 8080
DEFAULT_PING_INTERVAL = 60  # seconds
DEFAULT_POLL_INTERVAL = 60  # seconds (safety net; primary is push)

OPTION_USE_TRIGGER_WHEN_NO_SENSOR = "use_trigger_when_no_sensor"
OPTION_CREATE_SECONDARY_RELAY_BUTTON = "create_secondary_relay_button"
OPTION_PING_INTERVAL = "ping_interval"
OPTION_POLL_INTERVAL = "poll_interval"
OPTION_OPEN_TOO_LONG_MINUTES = "open_too_long_minutes"

# New: allow UI semantics to match the physical install
OPTION_COVER_DEVICE_CLASS = "cover_device_class"
DEFAULT_COVER_DEVICE_CLASS = "gate"
VALID_COVER_DEVICE_CLASSES: list[str] = ["gate", "garage", "door"]

STATE_OPEN = "open"
STATE_CLOSED = "closed"
STATE_NO_SENSOR = "no sensor"

ACTION_QUERY = "QUERY"
ACTION_TRIGGER = "TRIGGER"
ACTION_TRIGGER_SECONDARY = "TRIGGER_SECONDARY"
ACTION_OPEN = "OPEN"
ACTION_CLOSE = "CLOSE"
ACTION_RESTART = "RESTART"
