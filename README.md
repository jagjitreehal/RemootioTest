# Remootio for Home Assistant (HACS)

Local, push-based integration for the **Remootio** smart gate / garage door controller.

This integration talks directly to your Remootio over your LAN using Remootio's **Websocket API v3** (port **8080** by default).

**Upstream docs (Remootio):**
- https://docs.remootio.com/WebsocketApiDocs.pdf
- https://github.com/remootio/remootio-api-documentation/blob/main/websocket_api_v3_specification.md

## Features

- **Local + fast**: websocket connection with push events (`iot_class: local_push`)
- **Auto-discovery** via mDNS (`_remootio._tcp.local.`) when available
- **Cover entity** for the gate (open/close + optional “use TRIGGER when no sensor” mode)
- **Buttons**: Trigger, Open, Close, Restart, Refresh (and optional Secondary Trigger)
- **Sensors**: state, uptime, last event, event counter, last error, last error time
- **Diagnostics** (sanitized) for easy bug reports

## Installation

### HACS (custom repository)

1. Add this repository as a **custom repository** in HACS (Integration category).
2. Install the integration.
3. Restart Home Assistant.
4. Add **Remootio** via *Settings → Devices & services → Add integration*.

HACS publishing docs:
- https://www.hacs.xyz/docs/publish/integration/

### Manual

Copy `custom_components/remootio` into your Home Assistant `custom_components` folder and restart.

## Configuration

In the Remootio mobile app, enable the **Remootio Websocket API** and note down:
- Device IP / hostname
- API Auth Key (hex)
- API Secret Key (hex)

Then add the integration in Home Assistant and enter these values in the UI.

## Options

After setup, you can configure options in *Settings → Devices & services → Remootio → Configure*:
- **Use trigger when no sensor**: treat TRIGGER as toggle when the device reports "no sensor".
- **Create secondary relay button**: adds a button entity for the secondary relay.
- **Ping interval**: keepalive interval (seconds).
- **Poll interval**: fallback polling interval (seconds) to refresh state.

## Entities

**Cover**
- `cover.<name>_gate` (device class: garage)

**Buttons**
- Trigger / Open / Close / Restart / Refresh
- Optional: Trigger secondary relay

**Sensors**
- Gate state (open / closed / no sensor)
- Uptime (seconds)
- Last event type + attributes
- Event counter
- Last error + last error time

**Binary Sensors**
- Connected
- Relay triggered

## Services

The cover entity exposes two entity services:
- `remootio.trigger` (optional `duration`)
- `remootio.trigger_secondary` (optional `duration`)

## Troubleshooting

- Make sure your Home Assistant host can reach `ws://<remootio-ip>:8080`.
- If you get **Authentication failed**, re-check the API keys (hex) from the Remootio app.
- Enable debug logging in HA:
  ```yaml
  logger:
    default: info
    logs:
      custom_components.remootio: debug
  ```

## License

MIT

## Development

This repository is a Home Assistant custom integration. For local development, install dependencies
from `requirements.txt` and run linting with `ruff`:

```bash
pip install -r requirements.txt
ruff check custom_components
```

Local Home Assistant configuration and devcontainer settings are intentionally not tracked; use
your own environment setup when developing.
