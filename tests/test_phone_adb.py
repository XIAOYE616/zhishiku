"""ADB command construction and input guards; no device is required."""
import base64
import unittest
from unittest.mock import AsyncMock, patch

from services import phone_adb
from services.phone_adb import AdbError, PhoneInputError


class AdbCommandTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        phone_adb._ADB_KEYBOARD_CACHE.clear()

    async def test_devices_parse(self):
        output = "List of devices attached\nR58M123\tdevice model:MI_14\nXYZ\tunauthorized\n"
        with patch.object(phone_adb, "_run", AsyncMock(return_value=output)):
            devices = await phone_adb.devices()
        self.assertEqual(devices, [
            {"serial": "R58M123", "state": "device", "model": "MI_14"},
            {"serial": "XYZ", "state": "unauthorized", "model": None},
        ])

    async def test_screenshot_rejects_non_png(self):
        with patch.object(phone_adb, "_run", AsyncMock(return_value=b"not a png")):
            with self.assertRaises(AdbError):
                await phone_adb.screenshot("S")

    async def test_screenshot_accepts_png_signature(self):
        content = phone_adb.PNG_SIGNATURE + b"payload"
        with patch.object(phone_adb, "_run", AsyncMock(return_value=content)) as run:
            result = await phone_adb.screenshot("S")
        self.assertEqual(result, content)
        run.assert_awaited_once_with(["-s", "S", "exec-out", "screencap", "-p"], timeout=20, binary=True)

    async def test_tap_uses_selected_serial(self):
        with patch.object(phone_adb, "_run", AsyncMock(return_value="")) as run:
            await phone_adb.tap("S", 10, 20)
        run.assert_awaited_once_with(["-s", "S", "shell", "input", "tap", "10", "20"])

    async def test_shell_text_quotes_and_encodes_spaces(self):
        self.assertEqual(phone_adb.shell_text("hello world"), "hello%sworld")
        self.assertEqual(phone_adb.shell_text("a&b"), "'a&b'")

    async def test_non_ascii_text_is_rejected(self):
        with self.assertRaises(PhoneInputError):
            phone_adb.shell_text("中文")

    async def test_unicode_input_requires_adbkeyboard(self):
        with patch.object(phone_adb, "has_adb_keyboard", AsyncMock(return_value=False)):
            with self.assertRaises(PhoneInputError):
                await phone_adb.type_unicode("S", "笔记")

    async def test_unicode_input_uses_base64_broadcast(self):
        with patch.object(phone_adb, "has_adb_keyboard", AsyncMock(return_value=True)), \
                patch.object(phone_adb, "_run", AsyncMock(return_value="")) as run:
            await phone_adb.type_unicode("S", "笔记")
        payload = base64.b64encode("笔记".encode()).decode()
        run.assert_awaited_once_with(
            ["-s", "S", "shell", "am", "broadcast", "-a", "ADB_INPUT_B64", "--es", "msg", payload],
            timeout=20,
        )

    async def test_unknown_key_is_rejected(self):
        with self.assertRaises(PhoneInputError):
            await phone_adb.key("S", "launch")

    async def test_adb_keyboard_detection_is_cached(self):
        run = AsyncMock(return_value="com.android.adbkeyboard/.AdbIME")
        with patch.object(phone_adb, "_run", run):
            self.assertTrue(await phone_adb.has_adb_keyboard("S"))
            self.assertTrue(await phone_adb.has_adb_keyboard("S"))
        run.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
