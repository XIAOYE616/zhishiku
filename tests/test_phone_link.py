"""Loopback tests for the ESP32-S3 WebSocket link."""
import asyncio
import json
import unittest
from unittest.mock import patch

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from services import phone_link as link_module
from services.phone_link import PhoneLink

CONFIG = {"token": "t" * 40, "user_id": 1}


class PhoneLinkTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.link = PhoneLink(host="127.0.0.1", port=0)
        await self.link.start()
        self.url = f"ws://127.0.0.1:{self.link.port}/api/phone/link"
        self.config_patch = patch.object(link_module, "load_link_config", return_value=CONFIG)
        self.config_patch.start()

    async def asyncTearDown(self):
        self.config_patch.stop()
        await self.link.stop()

    async def hello(self, ws, token=None, **extra):
        await ws.send(json.dumps({"type": "hello", "token": token or CONFIG["token"], "fw": "0.1.0",
                                  "screen": {"w": 1080, "h": 2400}, "hid": {"max_x": 100, "max_y": 200},
                                  "caps": ["tap"], **extra}))

    async def test_bad_token_is_rejected_without_registration(self):
        async with connect(self.url) as ws:
            await self.hello(ws, token="x" * 40)
            with self.assertRaises(ConnectionClosed):
                await ws.recv()
        self.assertFalse(self.link.connected)

    async def test_action_is_acknowledged(self):
        async with connect(self.url) as ws:
            await self.hello(ws)
            ack = json.loads(await ws.recv())
            self.assertEqual(ack["type"], "hello_ack")
            self.assertTrue(self.link.connected)

            task = asyncio.create_task(self.link.send_action({"type": "tap", "x": 500, "y": 500}))
            command = json.loads(await asyncio.wait_for(ws.recv(), 2))
            self.assertEqual(command["type"], "action")
            self.assertEqual(command["action"]["x"], 500)
            await ws.send(json.dumps({"type": "ack", "id": command["id"], "ok": True}))

            self.assertEqual(await asyncio.wait_for(task, 2), {"ok": True})

    async def test_failed_ack_raises(self):
        async with connect(self.url) as ws:
            await self.hello(ws)
            await ws.recv()
            task = asyncio.create_task(self.link.send_action({"type": "tap", "x": 1, "y": 1}))
            command = json.loads(await asyncio.wait_for(ws.recv(), 2))
            await ws.send(json.dumps({"type": "ack", "id": command["id"], "ok": False, "error": "板子忙"}))
            with self.assertRaises(link_module.PhoneLinkError):
                await asyncio.wait_for(task, 2)

    async def test_action_without_device_raises(self):
        with self.assertRaises(link_module.PhoneLinkError):
            await self.link.send_action({"type": "tap", "x": 1, "y": 1})

    async def test_new_connection_replaces_old(self):
        first = await connect(self.url)
        await self.hello(first)
        await first.recv()
        second = await connect(self.url)
        await self.hello(second)
        await second.recv()
        with self.assertRaises(ConnectionClosed):
            await asyncio.wait_for(first.recv(), 2)
        await first.close()
        await second.close()


if __name__ == "__main__":
    unittest.main()
