"""LAN WebSocket link to the ESP32-S3 HID bridge.

The board connects out to the PC, so the web app never has to be exposed on
the LAN. One board is supported at a time; a new connection replaces the old.
"""
import asyncio
import json
import logging
import os
import secrets
import time
import uuid
from pathlib import Path

from websockets.asyncio.server import serve

logger = logging.getLogger("uvicorn.error")

CONFIG_PATH = Path(__file__).resolve().parents[1] / "hardware" / "phone.local.json"
ACTION_TIMEOUT = 8.0


class PhoneLinkError(RuntimeError):
    pass


def load_link_config() -> dict:
    try:
        value = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if len(value["token"]) < 32:
            raise ValueError("token too short")
        return value
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise PhoneLinkError("手机链路尚未配置，请运行 scripts/setup_phone_bridge.py") from error


class DeviceSession:
    def __init__(self, ws, *, fw, screen, hid, caps):
        self.ws = ws
        self.fw = fw
        self.screen = screen
        self.hid = hid
        self.caps = caps
        self.connected_at = time.time()
        self.last_pong = time.time()


class PhoneLink:
    def __init__(self, host: str | None = None, port: int | None = None):
        self.host = host or os.getenv("PHONE_LINK_HOST", "0.0.0.0")
        self.port = port if port is not None else int(os.getenv("PHONE_LINK_PORT", "8891"))
        self._server = None
        self._device: DeviceSession | None = None
        self._pending: dict[str, asyncio.Future] = {}
        self._send_lock = asyncio.Lock()
        self._heartbeat: asyncio.Task | None = None

    @property
    def listening(self) -> bool:
        return self._server is not None

    @property
    def connected(self) -> bool:
        return self._device is not None

    def status(self) -> dict:
        device = self._device
        return {
            "listening": self.listening,
            "port": self.port,
            "connected": device is not None,
            "device": None if device is None else {
                "fw": device.fw,
                "screen": device.screen,
                "hid": device.hid,
                "caps": device.caps,
                "connected_at": int(device.connected_at),
                "age_seconds": int(time.time() - device.connected_at),
            },
        }

    async def start(self) -> None:
        if self._server is not None:
            return
        self._server = await serve(self._handle, self.host, self.port, ping_interval=None, max_size=65536)
        if self.port == 0:
            socket = self._server.sockets[0]
            self.port = socket.getsockname()[1]
        logger.info("phone link listening on %s:%s", self.host, self.port)

    async def stop(self) -> None:
        if self._heartbeat:
            self._heartbeat.cancel()
            self._heartbeat = None
        device, self._device = self._device, None
        if device is not None:
            await _close(device.ws, 1001, "server stopping")
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        self._fail_pending(PhoneLinkError("链路已关闭"))

    async def send_action(self, action: dict, *, timeout: float = ACTION_TIMEOUT) -> dict:
        device = self._device
        if device is None:
            raise PhoneLinkError("ESP32-S3 未连接，请确认板子已上电并连上电脑")
        command_id = uuid.uuid4().hex
        future = asyncio.get_running_loop().create_future()
        self._pending[command_id] = future
        try:
            async with self._send_lock:
                await device.ws.send(json.dumps({"type": "action", "id": command_id, "action": action}, ensure_ascii=False))
            return await asyncio.wait_for(future, timeout)
        except asyncio.TimeoutError as error:
            raise PhoneLinkError("板子未确认指令，请检查 ESP32-S3 连接") from error
        finally:
            self._pending.pop(command_id, None)

    def _fail_pending(self, error: Exception) -> None:
        for future in list(self._pending.values()):
            if not future.done():
                future.set_exception(error)
        self._pending.clear()

    async def _handle(self, ws) -> None:
        try:
            raw = await asyncio.wait_for(ws.recv(), 8)
            hello = json.loads(raw)
            if not isinstance(hello, dict) or hello.get("type") != "hello":
                await _close(ws, 1008, "hello required")
                return
            config = load_link_config()
            if not secrets.compare_digest(str(hello.get("token", "")), config["token"]):
                logger.warning("phone link rejected: bad token")
                await _close(ws, 1008, "unauthorized")
                return
            session = DeviceSession(
                ws,
                fw=str(hello.get("fw", "unknown"))[:32],
                screen=hello.get("screen") if isinstance(hello.get("screen"), dict) else {},
                hid=hello.get("hid") if isinstance(hello.get("hid"), dict) else {},
                caps=hello.get("caps") if isinstance(hello.get("caps"), list) else [],
            )
            previous, self._device = self._device, session
            if previous is not None:
                await _close(previous.ws, 1013, "replaced")
            self._fail_pending(PhoneLinkError("板子已重新连接"))
            await ws.send(json.dumps({"type": "hello_ack", "server": "zhishiku", "protocol": 1}))
            logger.info("phone link connected fw=%s screen=%s", session.fw, session.screen)
            self._heartbeat = asyncio.create_task(self._heartbeat_loop(ws))
            async for message in ws:
                if isinstance(message, bytes):
                    continue
                try:
                    event = json.loads(message)
                except ValueError:
                    continue
                kind = event.get("type")
                if kind == "ack":
                    future = self._pending.get(str(event.get("id")))
                    if future is not None and not future.done():
                        if event.get("ok"):
                            future.set_result({"ok": True})
                        else:
                            future.set_exception(PhoneLinkError(str(event.get("error") or "板子执行失败")))
                elif kind == "pong":
                    session.last_pong = time.time()
        except (asyncio.TimeoutError, json.JSONDecodeError):
            await _close(ws, 1008, "handshake timeout")
        except Exception:
            logger.exception("phone link client failed")
        finally:
            if self._device is not None and self._device.ws is ws:
                self._device = None
                self._fail_pending(PhoneLinkError("板子已断开"))
            await _close(ws)

    async def _heartbeat_loop(self, ws) -> None:
        try:
            while True:
                await asyncio.sleep(15)
                device = self._device
                if device is None or device.ws is not ws:
                    return
                if time.time() - device.last_pong > 45:
                    logger.warning("phone link heartbeat timeout")
                    await ws.close(1001, "heartbeat timeout")
                    return
                await ws.send(json.dumps({"type": "ping", "ts": int(time.time())}))
        except (asyncio.CancelledError, Exception):
            return


async def _close(ws, code: int = 1000, reason: str = "") -> None:
    try:
        await ws.close(code, reason)
    except Exception:
        pass


link = PhoneLink()
