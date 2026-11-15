"""HTTP contract tests with fake device services; no database or phone needed."""
import unittest
from datetime import datetime
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from config.database import get_db
from dependencies.auth import get_current_user
from routers import phone as phone_router
from services.phone_adb import AdbError
from services.phone_tasks import TaskBusy


def png_bytes() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (60, 120), (10, 20, 30)).save(buffer, format="PNG")
    return buffer.getvalue()


def fake_task():
    now = datetime.now()
    return SimpleNamespace(
        id="task-1",
        goal="打开笔记",
        status="queued",
        controller="adb",
        max_actions=15,
        steps=[],
        summary=None,
        error=None,
        created_at=now,
        updated_at=now,
    )


class PhoneApiTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(phone_router.router)
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(userid=1)

        async def fake_db():
            yield None

        app.dependency_overrides[get_db] = fake_db
        self.client = TestClient(app)
        self.headers = {"Authorization": "Bearer test"}

    def test_status_reports_components(self):
        link = SimpleNamespace(connected=False, status=lambda: {"listening": True, "connected": False})
        with patch.object(phone_router.phone_adb, "devices", AsyncMock(return_value=[])), \
                patch.object(phone_router.phone_link, "link", link):
            response = self.client.get("/api/phone/status", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        data = response.json()["data"]
        self.assertTrue(data["adb"]["available"])
        self.assertFalse(data["link"]["connected"])
        self.assertNotIn("api_key", data["vision"])

    def test_status_survives_missing_adb(self):
        link = SimpleNamespace(connected=False, status=lambda: {"listening": False})
        with patch.object(phone_router.phone_adb, "devices", AsyncMock(side_effect=AdbError("未找到 adb"))), \
                patch.object(phone_router.phone_link, "link", link):
            response = self.client.get("/api/phone/status", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["data"]["adb"]["available"])

    def test_invalid_max_actions_is_rejected(self):
        response = self.client.post("/api/phone/tasks", headers=self.headers,
                                    json={"goal": "打开笔记", "max_actions": 0})
        self.assertEqual(response.status_code, 422)

    def test_busy_task_returns_409(self):
        with patch.object(phone_router.registry, "start", AsyncMock(side_effect=TaskBusy("已有任务"))):
            response = self.client.post("/api/phone/tasks", headers=self.headers, json={"goal": "打开笔记"})
        self.assertEqual(response.status_code, 409)

    def test_task_creation_returns_202(self):
        with patch.object(phone_router.registry, "start", AsyncMock(return_value=fake_task())):
            response = self.client.post("/api/phone/tasks", headers=self.headers,
                                        json={"goal": "打开笔记", "controller": "adb"})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["data"]["id"], "task-1")

    def test_missing_task_returns_404(self):
        with patch.object(phone_router.registry, "get", AsyncMock(return_value=None)):
            response = self.client.get("/api/phone/tasks/none", headers=self.headers)
        self.assertEqual(response.status_code, 404)

    def test_stop_missing_task_returns_404(self):
        with patch.object(phone_router.registry, "stop", AsyncMock(side_effect=LookupError())):
            response = self.client.post("/api/phone/tasks/none/stop", headers=self.headers)
        self.assertEqual(response.status_code, 404)

    def test_screenshot_returns_jpeg(self):
        with patch.object(phone_router.phone_adb, "screenshot", AsyncMock(return_value=png_bytes())):
            response = self.client.post("/api/phone/screenshot", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "image/jpeg")
        self.assertTrue(response.content.startswith(b"\xff\xd8"))

    def test_manual_action_without_phone_returns_503(self):
        link = SimpleNamespace(connected=False)
        with patch.object(phone_router.phone_link, "link", link), \
                patch.object(phone_router.phone_adb, "devices", AsyncMock(return_value=[])):
            response = self.client.post("/api/phone/actions", headers=self.headers,
                                        json={"type": "tap", "x": 10, "y": 20})
        self.assertEqual(response.status_code, 503)

    def test_manual_action_requires_coordinates(self):
        response = self.client.post("/api/phone/actions", headers=self.headers, json={"type": "tap"})
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
