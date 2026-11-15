"""Unit tests for action parsing and the vision loop, without a phone or model."""
import json
import unittest
from io import BytesIO

from PIL import Image

from services.phone_agent import (
    ActionParseError,
    HidController,
    PhoneAgent,
    PhoneInputError,
    encode_jpeg,
    image_size,
    parse_action,
)


def png(color=(20, 120, 200)) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (108, 240), color).save(buffer, format="PNG")
    return buffer.getvalue()


def reply(action: dict, thought: str = "测试") -> str:
    return json.dumps({"thought": thought, "action": action}, ensure_ascii=False)


class ParseActionTests(unittest.TestCase):
    def test_fenced_json_is_accepted_and_coordinates_clamped(self):
        text = '```json\n{"thought":"点","action":{"type":"tap","x":1200,"y":-5}}\n```'
        thought, action = parse_action(text)
        self.assertEqual(thought, "点")
        self.assertEqual(action, {"type": "tap", "x": 1000, "y": 0})

    def test_unknown_action_is_rejected(self):
        with self.assertRaises(ActionParseError):
            parse_action(reply({"type": "open_app"}))

    def test_missing_json_is_rejected(self):
        with self.assertRaises(ActionParseError):
            parse_action("我无法完成")

    def test_swipe_duration_is_bounded(self):
        _, action = parse_action(reply({"type": "swipe", "x1": 10, "y1": 20, "x2": 30, "y2": 40, "duration_ms": 99999}))
        self.assertEqual(action["duration_ms"], 3000)

    def test_unknown_key_is_rejected(self):
        with self.assertRaises(ActionParseError):
            parse_action(reply({"type": "key", "key": "launch"}))

    def test_non_numeric_wait_is_rejected(self):
        with self.assertRaises(ActionParseError):
            parse_action(reply({"type": "wait", "ms": "soon"}))


class ImageTests(unittest.TestCase):
    def test_size_and_jpeg_conversion(self):
        content = png()
        self.assertEqual(image_size(content), (108, 240))
        jpeg = encode_jpeg(content)
        self.assertTrue(jpeg.startswith(b"\xff\xd8"))


class FakeController:
    def __init__(self):
        self.calls = []

    async def tap(self, x, y):
        self.calls.append(("tap", x, y))

    async def swipe(self, x1, y1, x2, y2, duration_ms):
        self.calls.append(("swipe", x1, y1, x2, y2, duration_ms))

    async def type(self, text):
        self.calls.append(("type", text))

    async def key(self, name):
        self.calls.append(("key", name))


class AgentLoopTests(unittest.IsolatedAsyncioTestCase):
    async def test_tap_then_verified_done(self):
        controller = FakeController()
        replies = iter([
            reply({"type": "tap", "x": 500, "y": 500}),
            reply({"type": "done", "summary": "已打开笔记"}),
            '{"done": true, "reason": "笔记页面已打开"}',
        ])
        colors = iter([(0, 0, 0), (255, 255, 255), (255, 255, 255), (255, 255, 255)])

        async def capture():
            return png(next(colors))

        async def ask(messages):
            return next(replies)

        agent = PhoneAgent(capture, ask, controller, max_actions=5)
        steps = []
        result = await agent.run("打开笔记", on_step=lambda step: steps.append(step))

        self.assertEqual(result.status, "completed")
        self.assertEqual(result.summary, "已打开笔记")
        self.assertEqual(controller.calls, [("tap", 500, 500)])
        self.assertEqual(len(steps), 2)
        self.assertEqual(steps[0]["action"]["type"], "tap")

    async def test_max_actions_exhausted(self):
        controller = FakeController()

        async def capture():
            return png()

        async def ask(messages):
            return reply({"type": "tap", "x": 10, "y": 10})

        agent = PhoneAgent(capture, ask, controller, max_actions=2)
        result = await agent.run("不可能完成的目标")
        self.assertEqual(result.status, "failed")
        self.assertEqual(len(controller.calls), 2)

    async def test_stop_before_run(self):
        controller = FakeController()

        async def capture():
            return png()

        async def ask(messages):
            return reply({"type": "tap", "x": 1, "y": 1})

        agent = PhoneAgent(capture, ask, controller)
        agent.stop()
        result = await agent.run("目标")
        self.assertEqual(result.status, "stopped")
        self.assertEqual(controller.calls, [])

    async def test_failed_verification_continues_then_stops(self):
        controller = FakeController()
        replies = iter([
            reply({"type": "done", "summary": "好了"}),
            '{"done": false, "reason": "屏幕未变化"}',
        ])

        async def capture():
            return png()

        async def ask(messages):
            return next(replies)

        agent = PhoneAgent(capture, ask, controller, max_actions=1)
        result = await agent.run("目标")
        self.assertEqual(result.status, "failed")


class HidControllerTests(unittest.IsolatedAsyncioTestCase):
    async def test_non_ascii_text_is_rejected(self):
        class FakeLink:
            async def send_action(self, action):
                return {"ok": True}

        controller = HidController(FakeLink())
        with self.assertRaises(PhoneInputError):
            await controller.type("中文笔记")

    async def test_ascii_text_is_forwarded(self):
        sent = []

        class FakeLink:
            async def send_action(self, action):
                sent.append(action)
                return {"ok": True}

        controller = HidController(FakeLink())
        await controller.type("hello")
        self.assertEqual(sent, [{"type": "type", "text": "hello"}])


if __name__ == "__main__":
    unittest.main()
