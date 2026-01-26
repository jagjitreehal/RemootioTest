"""Remootio Websocket API v3 client.

Maintains a single websocket session and updates state via push events.
"""

from __future__ import annotations

import asyncio
import base64
import json
import secrets
import time
from dataclasses import asdict, dataclass, is_dataclass
from typing import Any, Callable

import aiohttp
import async_timeout
from cryptography.hazmat.primitives import padding as crypto_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .const import (
    ACTION_CLOSE,
    ACTION_OPEN,
    ACTION_QUERY,
    ACTION_RESTART,
    ACTION_TRIGGER,
    ACTION_TRIGGER_SECONDARY,
    LOGGER,
    STATE_OPEN,
)


class RemootioError(Exception):
    """Base error for Remootio client."""


class RemootioCommunicationError(RemootioError):
    """Communication error."""


class RemootioAuthenticationError(RemootioError):
    """Authentication error."""


@dataclass(slots=True)
class ServerHello:
    api_version: int
    message: str
    serial_number: str
    remootio_version: str


def _b64e(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _b64d(data: str) -> bytes:
    return base64.b64decode(data.encode("ascii"))


def _json_dumps(obj: Any) -> str:
    """Serialize JSON with compact separators."""
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=True)


def _aes_cbc_encrypt(key: bytes, iv: bytes, plaintext: bytes) -> bytes:
    padder = crypto_padding.PKCS7(128).padder()
    padded = padder.update(plaintext) + padder.finalize()
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
    encryptor = cipher.encryptor()
    return encryptor.update(padded) + encryptor.finalize()


def _aes_cbc_decrypt(key: bytes, iv: bytes, ciphertext: bytes) -> bytes:
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
    decryptor = cipher.decryptor()
    padded = decryptor.update(ciphertext) + decryptor.finalize()
    unpadder = crypto_padding.PKCS7(128).unpadder()
    return unpadder.update(padded) + unpadder.finalize()


def _hmac_sha256_b64(key: bytes, message: bytes) -> str:
    import hashlib
    import hmac

    digest = hmac.new(key, message, hashlib.sha256).digest()
    return _b64e(digest)


def _constant_time_equals(a: str, b: str) -> bool:
    import hmac

    return hmac.compare_digest(a, b)


class RemootioClient:
    """Stateful websocket client for Remootio Websocket API v3."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        api_auth_key_hex: str,
        api_secret_key_hex: str,
        *,
        ping_interval: int = 60,
    ) -> None:
        self._session = session
        self._host = host
        self._port = port

        # Validate key format early (ValueError on bad hex)
        self._api_auth_key = bytes.fromhex(api_auth_key_hex.strip())
        self._api_secret_key = bytes.fromhex(api_secret_key_hex.strip())
        self._ping_interval = max(15, int(ping_interval))

        self._ws: aiohttp.ClientWebSocketResponse | None = None

        self._runner_task: asyncio.Task | None = None
        self._receiver_task: asyncio.Task | None = None
        self._ping_task: asyncio.Task | None = None
        self._stop_event = asyncio.Event()
        self._ready_event = asyncio.Event()

        self._session_key: bytes | None = None
        self._last_action_id: int | None = None
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._action_lock = asyncio.Lock()

        self.server_hello: ServerHello | None = None
        self.connected: bool = False
        self.authenticated: bool = False

        self.state: str | None = None
        self.t100ms: int | None = None
        self.relay_triggered: bool | None = None
        self.last_error: str | None = None
        self.last_error_time: float | None = None
        self.last_event: dict[str, Any] | None = None
        self.last_event_cnt: int | None = None
        self.last_response: dict[str, Any] | None = None
        self._open_since: float | None = None

        self._last_pong_monotonic: float | None = None
        self._update_callback: Callable[[dict[str, Any]], None] | None = None

    @property
    def host(self) -> str:
        return self._host

    @property
    def port(self) -> int:
        return self._port

    def set_update_callback(self, cb: Callable[[dict[str, Any]], None]) -> None:
        self._update_callback = cb

    def _push_update(self) -> None:
        """Push state to coordinator/callback.

        MUST NOT raise (background task safety).
        """
        if self._update_callback is None:
            return
        try:
            self._update_callback(self.as_dict())
        except Exception as err:  # noqa: BLE001
            # Never let callback errors crash the websocket runner
            LOGGER.debug("Remootio update callback failed: %s", err)

    def as_dict(self) -> dict[str, Any]:
        def _to_dict(obj: Any) -> Any:
            if obj is None:
                return None
            if is_dataclass(obj):
                return asdict(obj)
            try:
                return vars(obj)
            except TypeError:
                return str(obj)

        return {
            "connected": self.connected,
            "authenticated": self.authenticated,
            "host": self._host,
            "port": self._port,
            "server_hello": _to_dict(self.server_hello),
            "state": self.state,
            "t100ms": self.t100ms,
            "relay_triggered": self.relay_triggered,
            "last_error": self.last_error,
            "last_error_time": self.last_error_time,
            "last_event": self.last_event,
            "last_event_cnt": self.last_event_cnt,
            "last_response": self.last_response,
            "open_since": self._open_since,
            "open_duration_seconds": self._open_duration_seconds(),
        }

    @property
    def runner_active(self) -> bool:
        return self._runner_task is not None and not self._runner_task.done()

    async def async_ensure_running(self) -> None:
        """Ensure the runner task is active."""
        if not self.runner_active:
            await self.async_start()

    async def async_request_reconnect(self, *, reason: str = "") -> None:
        """Request a reconnect of the websocket session."""
        await self._request_reconnect(reason=reason)

    @staticmethod
    def _parse_server_hello(payload: dict[str, Any]) -> ServerHello:
        return ServerHello(
            api_version=int(payload.get("apiVersion", 0)),
            message=str(payload.get("message", "")),
            serial_number=str(payload.get("serialNumber", "")),
            remootio_version=str(payload.get("remootioVersion", "")),
        )

    def _open_duration_seconds(self) -> int | None:
        if self._open_since is None:
            return None
        return max(0, int(time.time() - self._open_since))

    def _update_state(self, new_state: str | None) -> None:
        if new_state is None:
            return
        self.state = new_state
        if new_state == STATE_OPEN:
            if self._open_since is None:
                self._open_since = time.time()
            return
        self._open_since = None

    async def async_start(self) -> None:
        if self._runner_task and not self._runner_task.done():
            return
        self._stop_event.clear()
        self._ready_event.clear()
        self._runner_task = asyncio.create_task(self._run(), name="remootio_ws_runner")

    async def async_stop(self) -> None:
        import contextlib

        self._stop_event.set()
        self._ready_event.clear()

        # Cancel receiver/ping first to stop I/O
        if self._receiver_task:
            self._receiver_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._receiver_task
            self._receiver_task = None

        if self._ping_task:
            self._ping_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._ping_task
            self._ping_task = None

        if self._runner_task:
            self._runner_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._runner_task
            self._runner_task = None

        await self._disconnect()

    async def async_wait_ready(self, timeout: float = 20) -> None:
        try:
            async with async_timeout.timeout(timeout):
                await self._ready_event.wait()
        except (asyncio.TimeoutError, TimeoutError) as err:
            raise RemootioCommunicationError("Timed out waiting for Remootio session") from err

    async def _disconnect(self) -> None:
        import contextlib

        self.connected = False
        self.authenticated = False
        self._ready_event.clear()
        self._open_since = None

        if self._receiver_task:
            self._receiver_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._receiver_task
            self._receiver_task = None

        if self._ping_task:
            self._ping_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._ping_task
            self._ping_task = None

        if self._ws is not None and not self._ws.closed:
            with contextlib.suppress(Exception):
                await self._ws.close()

        self._ws = None
        self._session_key = None
        self._last_action_id = None

        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(RemootioCommunicationError("Disconnected"))
        self._pending.clear()
        self._push_update()

    async def _request_reconnect(self, *, reason: str = "") -> None:
        """Force the current websocket to close so the runner reconnects."""
        ws = self._ws
        if ws is None or ws.closed:
            return
        if reason:
            LOGGER.debug("Remootio reconnect requested: %s", reason)
        try:
            await ws.close()
        except Exception as err:  # noqa: BLE001
            LOGGER.debug("Failed to close websocket during reconnect request: %s", err)

    async def _run(self) -> None:
        backoff = 1
        while not self._stop_event.is_set():
            try:
                await self._connect_and_run_session()
                backoff = 1

            except asyncio.CancelledError:
                # CancelledError can happen during device reboot / socket teardown.
                # Only stop the runner when we explicitly requested stop.
                if self._stop_event.is_set():
                    break

                self._set_error("Websocket session cancelled unexpectedly; reconnecting")
                await self._disconnect()
                await asyncio.sleep(min(5, backoff))
                backoff = min(60, backoff * 2)
                continue

            except RemootioAuthenticationError as err:
                self._set_error(str(err))
                await self._disconnect()
                await asyncio.sleep(min(60, backoff))
                backoff = min(60, backoff * 2)

            except Exception as err:  # noqa: BLE001
                self._set_error(f"{type(err).__name__}: {err}")
                await self._disconnect()
                await asyncio.sleep(min(60, backoff))
                backoff = min(60, backoff * 2)

    def _set_error(self, message: str) -> None:
        self.last_error = message
        self.last_error_time = time.time()
        LOGGER.debug("Remootio error: %s", message)
        self._push_update()

    async def _connect_and_run_session(self) -> None:
        """Connect, authenticate, then run until disconnect."""
        url = f"ws://{self._host}:{self._port}"
        LOGGER.debug("Connecting to Remootio websocket: %s", url)

        try:
            async with async_timeout.timeout(10):
                self._ws = await self._session.ws_connect(
                    url,
                    autoping=False,
                    heartbeat=None,
                    timeout=10,
                )
        except Exception as err:  # noqa: BLE001
            raise RemootioCommunicationError(f"Failed to connect to {url}: {err}") from err

        self.connected = True
        self.authenticated = False
        self._last_pong_monotonic = None
        self._push_update()

        # HELLO
        await self._send_basic({"type": "HELLO"})
        hello = await self._recv_json(timeout=10)
        if hello.get("type") != "SERVER_HELLO":
            raise RemootioCommunicationError(f"Unexpected HELLO response: {hello}")
        self.server_hello = self._parse_server_hello(hello)
        self._push_update()

        # AUTH
        await self._send_basic({"type": "AUTH"})
        challenge_frame = await self._recv_json(timeout=10)
        if challenge_frame.get("type") != "ENCRYPTED":
            if challenge_frame.get("type") == "ERROR":
                raise RemootioAuthenticationError(
                    str(challenge_frame.get("errorMessage", "authentication error"))
                )
            raise RemootioCommunicationError(f"Expected ENCRYPTED challenge, got: {challenge_frame}")

        challenge_payload = self._decrypt_encrypted_frame(challenge_frame, aes_key=self._api_secret_key)
        if challenge_payload.get("type") != "CHALLENGE":
            raise RemootioCommunicationError(f"Unexpected challenge payload: {challenge_payload}")

        challenge = challenge_payload.get("challenge") or {}
        session_key_b64 = challenge.get("sessionKey")
        initial_action_id = challenge.get("initialActionId")
        if not session_key_b64 or initial_action_id is None:
            raise RemootioCommunicationError(f"Invalid challenge fields: {challenge_payload}")
        self._session_key = _b64d(str(session_key_b64))
        self._last_action_id = int(initial_action_id)

        # Start receiver loop before sending first action
        self._receiver_task = asyncio.create_task(self._receive_loop(), name="remootio_ws_receive")

        # Complete authentication by sending a QUERY action
        await self.async_send_action(ACTION_QUERY)
        self.authenticated = True
        self._ready_event.set()
        self._push_update()

        # Start keepalive pings
        self._ping_task = asyncio.create_task(self._ping_loop(), name="remootio_ws_ping")

        # Wait until receiver ends (disconnect/error) or stop requested
        assert self._receiver_task is not None
        await self._receiver_task

    async def _receive_loop(self) -> None:
        """Receive and handle websocket messages until disconnect."""
        assert self._ws is not None
        ws = self._ws

        while not self._stop_event.is_set():
            try:
                msg = await ws.receive(timeout=self._ping_interval + 30)
            except asyncio.TimeoutError as err:
                raise RemootioCommunicationError(f"Receive timeout: {err}") from err

            if msg.type == aiohttp.WSMsgType.TEXT:
                await self._handle_text(msg.data)
                continue

            if msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED):
                raise RemootioCommunicationError("Websocket closed")

            if msg.type == aiohttp.WSMsgType.ERROR:
                raise RemootioCommunicationError(f"Websocket error: {ws.exception()}")

        return

    async def _ping_loop(self) -> None:
        import contextlib

        while not self._stop_event.is_set() and self._ws is not None and not self._ws.closed:
            await asyncio.sleep(self._ping_interval)
            try:
                await self._send_basic({"type": "PING"})
                if (
                    self._last_pong_monotonic is not None
                    and (time.monotonic() - self._last_pong_monotonic) > (self._ping_interval * 2.5)
                ):
                    raise RemootioCommunicationError("PONG timeout")
            except Exception as err:  # noqa: BLE001
                self._set_error(str(err))
                if self._ws is not None and not self._ws.closed:
                    with contextlib.suppress(Exception):
                        await self._ws.close()
                return

    async def _send_basic(self, frame: dict[str, Any]) -> None:
        if self._ws is None or self._ws.closed:
            raise RemootioCommunicationError("Not connected")
        await self._ws.send_str(_json_dumps(frame))

    async def _recv_json(self, *, timeout: float = 10) -> dict[str, Any]:
        if self._ws is None:
            raise RemootioCommunicationError("Not connected")
        try:
            async with async_timeout.timeout(timeout):
                while True:
                    msg = await self._ws.receive()
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        return json.loads(msg.data)
                    if msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED):
                        raise RemootioCommunicationError("Websocket closed")
                    if msg.type == aiohttp.WSMsgType.ERROR:
                        raise RemootioCommunicationError(f"Websocket error: {self._ws.exception()}")
        except asyncio.TimeoutError as err:
            raise RemootioCommunicationError("Timed out waiting for message") from err

    async def _handle_text(self, data: str) -> None:
        try:
            frame = json.loads(data)
        except json.JSONDecodeError:
            LOGGER.debug("Ignoring non-JSON message: %s", data)
            return

        ftype = frame.get("type")
        if ftype == "PONG":
            self._last_pong_monotonic = time.monotonic()
            return

        if ftype == "ERROR":
            msg = str(frame.get("errorMessage", "error"))
            self._set_error(msg)
            # Keep existing behaviour: treat ERROR as auth/session-fatal.
            raise RemootioAuthenticationError(msg)

        if ftype != "ENCRYPTED":
            LOGGER.debug("Ignoring BASIC frame: %s", frame)
            return

        if self._session_key is None:
            payload = self._decrypt_encrypted_frame(frame, aes_key=self._api_secret_key)
        else:
            payload = self._decrypt_encrypted_frame(frame, aes_key=self._session_key)

        await self._handle_payload(payload)

    async def _handle_payload(self, payload: dict[str, Any]) -> None:
        if "response" in payload:
            resp = payload["response"]
            self.last_response = resp

            self._update_state(resp.get("state", self.state))
            self.t100ms = resp.get("t100ms", self.t100ms)
            self.relay_triggered = resp.get("relayTriggered", self.relay_triggered)

            error_code = resp.get("errorCode")
            success = resp.get("success")
            if success is False and error_code:
                self._set_error(str(error_code))

            try:
                resp_id = int(resp.get("id"))
            except Exception:  # noqa: BLE001
                resp_id = None

            if resp_id is not None and resp_id in self._pending:
                fut = self._pending.pop(resp_id)
                if not fut.done():
                    fut.set_result(resp)

            self._push_update()
            return

        if "event" in payload:
            event = payload["event"]
            self.last_event = event
            self._update_state(event.get("state", self.state))
            self.t100ms = event.get("t100ms", self.t100ms)

            cnt = event.get("cnt")
            if cnt is not None:
                try:
                    self.last_event_cnt = int(cnt)
                except Exception:  # noqa: BLE001
                    pass

            self._push_update()
            return

        LOGGER.debug("Ignoring payload: %s", payload)

    def _decrypt_encrypted_frame(self, frame: dict[str, Any], *, aes_key: bytes) -> dict[str, Any]:
        data = frame.get("data")
        mac = frame.get("mac")
        if not isinstance(data, dict) or not isinstance(mac, str):
            raise RemootioCommunicationError(f"Invalid ENCRYPTED frame: {frame}")

        # Compute expected MAC over JSON stringified data object (iv,payload)
        mac_base = _json_dumps({"iv": data.get("iv"), "payload": data.get("payload")}).encode("utf-8")
        expected = _hmac_sha256_b64(self._api_auth_key, mac_base)
        if not _constant_time_equals(expected, mac):
            raise RemootioAuthenticationError("Invalid MAC (message authentication code)")

        iv_b64 = data.get("iv")
        payload_b64 = data.get("payload")
        if not isinstance(iv_b64, str) or not isinstance(payload_b64, str):
            raise RemootioCommunicationError("Missing iv/payload")

        iv = _b64d(iv_b64)
        ciphertext = _b64d(payload_b64)
        plaintext = _aes_cbc_decrypt(aes_key, iv, ciphertext)

        try:
            return json.loads(plaintext.decode("utf-8"))
        except Exception as err:  # noqa: BLE001
            raise RemootioCommunicationError(f"Failed to decode payload JSON: {err}") from err

    def _encrypt_payload(self, payload: dict[str, Any], *, aes_key: bytes) -> dict[str, Any]:
        iv = secrets.token_bytes(16)
        plaintext = _json_dumps(payload).encode("utf-8")
        ciphertext = _aes_cbc_encrypt(aes_key, iv, plaintext)

        data = {"iv": _b64e(iv), "payload": _b64e(ciphertext)}
        mac_base = _json_dumps(data).encode("utf-8")
        mac = _hmac_sha256_b64(self._api_auth_key, mac_base)

        return {"type": "ENCRYPTED", "data": data, "mac": mac}

    async def async_send_action(self, action_type: str, *, duration: int | None = None) -> dict[str, Any]:
        if self._ws is None or self._ws.closed:
            raise RemootioCommunicationError("Not connected")
        if self._session_key is None or self._last_action_id is None:
            raise RemootioAuthenticationError("Not authenticated")

        async with self._action_lock:
            action_id = (self._last_action_id + 1) % 0x7FFFFFFF
            self._last_action_id = action_id

            action: dict[str, Any] = {"type": action_type, "id": action_id}
            if duration is not None:
                action["duration"] = int(duration)

            payload = {"action": action}
            encrypted = self._encrypt_payload(payload, aes_key=self._session_key)

            fut: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
            self._pending[action_id] = fut

            await self._ws.send_str(_json_dumps(encrypted))

        try:
            async with async_timeout.timeout(12):
                return await fut
        except asyncio.TimeoutError as err:
            self._pending.pop(action_id, None)
            raise RemootioCommunicationError(f"Timed out waiting for response to {action_type}") from err

    async def async_query(self) -> dict[str, Any]:
        return await self.async_send_action(ACTION_QUERY)

    async def async_trigger(self, *, duration: int | None = None) -> dict[str, Any]:
        return await self.async_send_action(ACTION_TRIGGER, duration=duration)

    async def async_trigger_secondary(self, *, duration: int | None = None) -> dict[str, Any]:
        return await self.async_send_action(ACTION_TRIGGER_SECONDARY, duration=duration)

    async def async_open(self, *, duration: int | None = None) -> dict[str, Any]:
        return await self.async_send_action(ACTION_OPEN, duration=duration)

    async def async_close(self, *, duration: int | None = None) -> dict[str, Any]:
        return await self.async_send_action(ACTION_CLOSE, duration=duration)

    async def async_restart(self) -> dict[str, Any]:
        """Restart the Remootio device.

        The device may reboot before replying, so timeouts/disconnects are expected.
        We also force a reconnect to recover quickly.
        """
        resp: dict[str, Any] = {}
        try:
            resp = await self.async_send_action(ACTION_RESTART)
        except RemootioCommunicationError as err:
            LOGGER.debug("Restart likely interrupted response: %s", err)
        finally:
            await self._request_reconnect(reason="device restart requested")
        return resp

    @classmethod
    async def async_test_connection(
        cls,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        api_auth_key_hex: str,
        api_secret_key_hex: str,
    ) -> tuple[ServerHello, dict[str, Any]]:
        """Connect, authenticate, QUERY, then disconnect. Used by config flow validation."""
        url = f"ws://{host}:{port}"
        ws: aiohttp.ClientWebSocketResponse | None = None

        client = cls(
            session=session,
            host=host,
            port=port,
            api_auth_key_hex=api_auth_key_hex,
            api_secret_key_hex=api_secret_key_hex,
            ping_interval=60,
        )

        async def receiver() -> None:
            assert ws is not None
            while True:
                msg = await ws.receive(timeout=10)
                if msg.type == aiohttp.WSMsgType.TEXT:
                    await client._handle_text(msg.data)
                    continue
                if msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED):
                    raise RemootioCommunicationError("Websocket closed")
                if msg.type == aiohttp.WSMsgType.ERROR:
                    raise RemootioCommunicationError(f"Websocket error: {ws.exception()}")
            return

        try:
            async with async_timeout.timeout(10):
                ws = await session.ws_connect(url, autoping=False, heartbeat=None, timeout=10)
            client._ws = ws

            await client._send_basic({"type": "HELLO"})
            hello = await client._recv_json(timeout=10)
            if hello.get("type") != "SERVER_HELLO":
                raise RemootioCommunicationError(f"Unexpected HELLO response: {hello}")
            client.server_hello = client._parse_server_hello(hello)

            await client._send_basic({"type": "AUTH"})
            challenge_frame = await client._recv_json(timeout=10)
            if challenge_frame.get("type") != "ENCRYPTED":
                if challenge_frame.get("type") == "ERROR":
                    raise RemootioAuthenticationError(
                        str(challenge_frame.get("errorMessage", "authentication error"))
                    )
                raise RemootioCommunicationError(f"Expected ENCRYPTED challenge, got: {challenge_frame}")

            challenge_payload = client._decrypt_encrypted_frame(challenge_frame, aes_key=client._api_secret_key)
            if challenge_payload.get("type") != "CHALLENGE":
                raise RemootioCommunicationError(f"Unexpected challenge payload: {challenge_payload}")

            challenge = challenge_payload.get("challenge") or {}
            session_key_b64 = challenge.get("sessionKey")
            initial_action_id = challenge.get("initialActionId")
            if not session_key_b64 or initial_action_id is None:
                raise RemootioCommunicationError(f"Invalid challenge fields: {challenge_payload}")
            client._session_key = _b64d(str(session_key_b64))
            client._last_action_id = int(initial_action_id)

            recv_task = asyncio.create_task(receiver())
            try:
                response = await client.async_send_action(ACTION_QUERY)
                assert client.server_hello is not None
                return client.server_hello, response
            finally:
                recv_task.cancel()
        finally:
            if ws is not None and not ws.closed:
                await ws.close()
