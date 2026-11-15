import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from dotenv import load_dotenv
load_dotenv()

from PIL import Image
from fastapi import FastAPI
from fastapi.testclient import TestClient
from config.database import get_db
from routers.device import router
from services import device_bridge as bridge


class DeviceBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config = Path(self.temp.name) / "device.json"
        self.config.write_text(json.dumps({"token": "k" * 64, "user_id": 10086}))
        self.config_patch = patch.object(bridge, "CONFIG_PATH", self.config)
        self.config_patch.start()
        app = FastAPI()
        app.include_router(router)

        async def fake_db():
            yield None

        app.dependency_overrides[get_db] = fake_db
        self.client = TestClient(app)
        self.headers = {"X-Device-Key": "k" * 64, "Content-Type": "image/jpeg"}
        output = io.BytesIO()
        Image.new("RGB", (16, 16)).save(output, format="JPEG")
        self.jpeg = output.getvalue()

    def tearDown(self):
        self.client.close()
        self.config_patch.stop()
        self.temp.cleanup()

    def test_unpaired_request_rejected_before_inference(self):
        with patch.object(bridge, "describe_image", new_callable=AsyncMock) as vision:
            reply = self.client.post("/api/device/capture", content=self.jpeg)
            self.assertEqual(reply.status_code, 401)
            vision.assert_not_called()

    def test_invalid_and_oversized_images_rejected(self):
        self.assertEqual(self.client.post("/api/device/capture", headers=self.headers, content=b"bad").status_code, 422)
        self.assertEqual(self.client.post("/api/device/capture", headers=self.headers, content=b"a" * (bridge.MAX_IMAGE_BYTES + 1)).status_code, 413)
        self.assertEqual(self.client.post("/api/device/capture", headers={"X-Device-Key": "k" * 64}, content=self.jpeg).status_code, 415)

    def test_success_needs_no_tts_and_uses_bound_owner(self):
        with patch.object(bridge, "describe_image", new_callable=AsyncMock, return_value="一本书"), patch.object(
            bridge, "answer_with_knowledge", new_callable=AsyncMock, return_value="书籍识别成功"
        ) as answer:
            result = self.client.post("/api/device/capture", headers=self.headers, content=self.jpeg)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.text, "书籍识别成功")
            self.assertEqual(answer.call_args.args[1], 10086)
            self.assertTrue(result.headers["content-type"].startswith("text/plain"))

    def test_provider_exception_does_not_leak_secrets(self):
        with patch.object(bridge, "describe_image", new_callable=AsyncMock, side_effect=RuntimeError("secret-key")):
            result = self.client.post("/api/device/capture", headers=self.headers, content=self.jpeg)
            self.assertEqual(result.status_code, 502)
            self.assertNotIn("secret-key", result.text)

    def test_reply_limit_preserves_utf8(self):
        reply = bridge.screen_text("中文" * 2000)
        self.assertLessEqual(len(reply.encode()), bridge.MAX_REPLY_BYTES)
        self.assertNotIn("\ufffd", reply)


if __name__ == "__main__":
    unittest.main()
