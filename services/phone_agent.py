"""Vision-driven phone control loop.

The model only ever sees a screenshot and a short action history; it returns
one JSON action per step. Execution is delegated to an ADB or HID controller,
and the result is verified against a fresh screenshot.
"""
import asyncio
import base64
import json
import logging
import os
import time
from dataclasses import dataclass, field
from io import BytesIO

from PIL import Image
from openai import AsyncOpenAI

from services import phone_adb
from services.phone_adb import PhoneInputError

logger = logging.getLogger("uvicorn.error")

MAX_IMAGE_SIDE = 1280
ALLOWED_ACTIONS = {"tap", "swipe", "type", "key", "wait", "done", "fail"}
SYSTEM_PROMPT = (
    "你是手机操作代理。你会收到一张手机截图和一个目标，每次只输出一个 JSON 对象，"
    "格式为 {\"thought\":\"一句话\",\"action\":{...}}，不要输出 Markdown 或额外解释。\n"
    "可用动作：\n"
    "- {\"type\":\"tap\",\"x\":0,\"y\":0}\n"
    "- {\"type\":\"swipe\",\"x1\":0,\"y1\":0,\"x2\":0,\"y2\":0,\"duration_ms\":300}\n"
    "- {\"type\":\"type\",\"text\":\"...\"}\n"
    "- {\"type\":\"key\",\"key\":\"back|home|recents|enter|delete\"}\n"
    "- {\"type\":\"wait\",\"ms\":500}\n"
    "- {\"type\":\"done\",\"summary\":\"完成说明\"}\n"
    "- {\"type\":\"fail\",\"reason\":\"原因\"}\n"
    "坐标范围 0-1000，相对整张截图，x 向右增大，y 向下增大。"
    "先看屏幕再行动，一步只做一件事；不确定时先 tap 打开目标。"
    "只有目标确实完成时才返回 done。"
)
VERIFY_PROMPT = (
    "你是结果核验器。根据截图判断目标是否已经完成，只输出 JSON："
    "{\"done\":true或false,\"reason\":\"简短理由\"}。看不清或不确定时 done 为 false。"
)


class PhoneAgentError(RuntimeError):
    pass


class ActionParseError(ValueError):
    pass


@dataclass
class AgentResult:
    status: str
    summary: str | None = None
    error: str | None = None
    steps: list[dict] = field(default_factory=list)


def vision_config() -> dict:
    key = (
        os.getenv("PHONE_VISION_API_KEY", "").strip()
        or os.getenv("DEVICE_VISION_API_KEY", "").strip()
        or os.getenv("QWEN_API_KEY", "").strip()
    )
    base_url = (
        os.getenv("PHONE_VISION_BASE_URL", "").strip()
        or os.getenv("DEVICE_VISION_BASE_URL", "").strip()
        or "https://dashscope.aliyuncs.com/compatible-mode/v1"
    )
    model = (
        os.getenv("PHONE_VISION_MODEL", "").strip()
        or os.getenv("DEVICE_VISION_MODEL", "").strip()
        or "qwen3-vl-plus"
    )
    return {"configured": bool(key), "base_url": base_url, "model": model, "api_key": key}


def image_size(content: bytes) -> tuple[int, int]:
    try:
        with Image.open(BytesIO(content)) as image:
            return image.size
    except Exception as error:
        raise PhoneAgentError("截图无法解析") from error


def encode_jpeg(content: bytes) -> bytes:
    try:
        with Image.open(BytesIO(content)) as image:
            image = image.convert("RGB")
            if max(image.size) > MAX_IMAGE_SIDE:
                ratio = MAX_IMAGE_SIDE / max(image.size)
                image = image.resize((max(1, int(image.width * ratio)), max(1, int(image.height * ratio))))
            buffer = BytesIO()
            image.save(buffer, format="JPEG", quality=80, optimize=True)
            return buffer.getvalue()
    except Exception as error:
        raise PhoneAgentError("截图无法转换为 JPEG") from error


def _data_url(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")


def _clamp(value, low=0, high=1000) -> int:
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError) as error:
        raise ActionParseError("坐标必须是数字") from error
    return max(low, min(high, number))


def _int(value, default: int, low: int, high: int) -> int:
    try:
        number = int(value if value is not None else default)
    except (TypeError, ValueError) as error:
        raise ActionParseError("数值参数无效") from error
    return max(low, min(high, number))


def parse_action(reply: str) -> tuple[str, dict]:
    """Parse the first JSON object in a model reply and validate its action."""
    if not isinstance(reply, str) or not reply.strip():
        raise ActionParseError("模型未返回内容")
    start = reply.find("{")
    if start < 0:
        raise ActionParseError("模型未返回 JSON")
    try:
        payload, _ = json.JSONDecoder().raw_decode(reply[start:])
    except ValueError as error:
        raise ActionParseError("模型返回的 JSON 不完整") from error
    if not isinstance(payload, dict) or not isinstance(payload.get("action"), dict):
        raise ActionParseError("JSON 缺少 action 字段")
    action = payload["action"]
    kind = str(action.get("type", "")).lower()
    if kind not in ALLOWED_ACTIONS:
        raise ActionParseError(f"不支持的动作：{kind or '空'}")
    thought = str(payload.get("thought", ""))[:200]

    if kind == "tap":
        return thought, {"type": "tap", "x": _clamp(action.get("x")), "y": _clamp(action.get("y"))}
    if kind == "swipe":
        return thought, {
            "type": "swipe",
            "x1": _clamp(action.get("x1")),
            "y1": _clamp(action.get("y1")),
            "x2": _clamp(action.get("x2")),
            "y2": _clamp(action.get("y2")),
            "duration_ms": _int(action.get("duration_ms"), 300, 50, 3000),
        }
    if kind == "type":
        text = str(action.get("text", ""))
        if not text:
            raise ActionParseError("type 动作缺少 text")
        return thought, {"type": "type", "text": text[:2000]}
    if kind == "key":
        name = str(action.get("key", "")).lower()
        if name not in phone_adb.KEYCODES:
            raise ActionParseError(f"不支持的按键：{name or '空'}")
        return thought, {"type": "key", "key": name}
    if kind == "wait":
        return thought, {"type": "wait", "ms": _int(action.get("ms"), 500, 50, 5000)}
    if kind == "done":
        return thought, {"type": "done", "summary": str(action.get("summary", ""))[:500]}
    return thought, {"type": "fail", "reason": str(action.get("reason", ""))[:500]}


def _fingerprint(jpeg: bytes) -> int:
    with Image.open(BytesIO(jpeg)) as image:
        small = image.convert("L").resize((9, 8), Image.LANCZOS)
        pixels = list(small.tobytes())
    bits = 0
    for row in range(8):
        for column in range(8):
            bits = (bits << 1) | (pixels[row * 9 + column] > pixels[row * 9 + column + 1])
    return bits


def _changed(before: int | None, after: int) -> bool:
    return before is None or bin(before ^ after).count("1") > 4


class AdbController:
    def __init__(self, serial: str | None, width: int, height: int):
        self.serial = serial
        self.width = width
        self.height = height

    def _px(self, value: int, size: int) -> int:
        return max(0, min(size - 1, round(value / 1000 * (size - 1))))

    async def tap(self, x: int, y: int) -> None:
        await phone_adb.tap(self.serial, self._px(x, self.width), self._px(y, self.height))

    async def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int) -> None:
        await phone_adb.swipe(
            self.serial,
            self._px(x1, self.width), self._px(y1, self.height),
            self._px(x2, self.width), self._px(y2, self.height),
            duration_ms,
        )

    async def type(self, text: str) -> None:
        await phone_adb.input_text(self.serial, text)

    async def key(self, name: str) -> None:
        await phone_adb.key(self.serial, name)


class HidController:
    def __init__(self, link):
        self.link = link

    async def tap(self, x: int, y: int) -> None:
        await self.link.send_action({"type": "tap", "x": x, "y": y})

    async def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int) -> None:
        await self.link.send_action(
            {"type": "swipe", "x1": x1, "y1": y1, "x2": x2, "y2": y2, "duration_ms": duration_ms}
        )

    async def type(self, text: str) -> None:
        if not text.isascii():
            raise PhoneInputError("HID 只能输入 ASCII；中文请安装 ADBKeyboard 并改用 ADB 控制器")
        await self.link.send_action({"type": "type", "text": text})

    async def key(self, name: str) -> None:
        await self.link.send_action({"type": "key", "key": name})


class PhoneAgent:
    def __init__(self, capture, ask, controller, *, max_actions: int = 15, max_seconds: float = 300):
        self.capture = capture
        self.ask = ask
        self.controller = controller
        self.max_actions = max_actions
        self.max_seconds = max_seconds
        self._stop = asyncio.Event()

    def stop(self) -> None:
        self._stop.set()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    async def run(self, goal: str, on_step=None) -> AgentResult:
        steps: list[dict] = []
        started = time.monotonic()
        previous_fingerprint = None
        parse_failures = 0

        for index in range(1, self.max_actions + 1):
            if self.stopped:
                return AgentResult("stopped", error="已停止", steps=steps)
            if time.monotonic() - started > self.max_seconds:
                return AgentResult("failed", error="任务超时", steps=steps)

            png = await self.capture()
            width, height = image_size(png)
            jpeg = encode_jpeg(png)
            fingerprint = _fingerprint(jpeg)
            reply = await self.ask(self._messages(goal, jpeg, width, height, steps))
            try:
                thought, action = parse_action(reply)
            except ActionParseError as error:
                parse_failures += 1
                if parse_failures >= 3:
                    raise PhoneAgentError(f"模型连续返回无效动作：{error}") from error
                step = self._step(index, "模型输出无法解析", {"type": "parse_error"}, f"重试：{error}", False)
                steps.append(step)
                await _emit(on_step, step)
                continue
            parse_failures = 0

            if action["type"] == "done":
                summary = action.get("summary", "")
                verified, reason = await self._verify(goal)
                if verified:
                    step = self._step(index, thought, action, "ok", True)
                    steps.append(step)
                    await _emit(on_step, step)
                    return AgentResult("completed", summary=summary or reason, steps=steps)
                steps.append(self._step(index, thought, action, f"核验未通过：{reason}", _changed(previous_fingerprint, fingerprint)))
                await _emit(on_step, steps[-1])
                continue

            if action["type"] == "fail":
                reason = action.get("reason", "模型判定无法完成")
                return AgentResult("failed", error=f"无法完成：{reason}", steps=steps)

            if action["type"] == "wait":
                await asyncio.sleep(action["ms"] / 1000)
                result = "waited"
            else:
                await self._execute(action)
                result = "ok"

            next_png = await self.capture()
            next_fingerprint = _fingerprint(encode_jpeg(next_png))
            changed = _changed(fingerprint, next_fingerprint)
            previous_fingerprint = fingerprint
            step = self._step(index, thought, action, result, changed)
            steps.append(step)
            await _emit(on_step, step)

        return AgentResult("failed", error=f"超过 {self.max_actions} 步仍未完成", steps=steps)

    async def _execute(self, action: dict) -> None:
        kind = action["type"]
        if kind == "tap":
            await self.controller.tap(action["x"], action["y"])
        elif kind == "swipe":
            await self.controller.swipe(action["x1"], action["y1"], action["x2"], action["y2"], action["duration_ms"])
        elif kind == "type":
            await self.controller.type(action["text"])
        elif kind == "key":
            await self.controller.key(action["key"])

    def _messages(self, goal: str, jpeg: bytes, width: int, height: int, steps: list[dict]) -> list[dict]:
        history = "\n".join(
            f"第{s['index']}步：{s['action'].get('type')} → {s['result']}，画面{'有' if s.get('changed') else '无'}变化"
            for s in steps[-6:]
        ) or "暂无"
        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": [
                {"type": "text", "text": (
                    f"目标：{goal}\n截图尺寸：{width}x{height}\n最近动作：\n{history}\n"
                    f"当前是第 {len(steps) + 1} 步，请给出下一个动作。"
                )},
                {"type": "image_url", "image_url": {"url": _data_url(jpeg)}},
            ]},
        ]

    async def _verify(self, goal: str) -> tuple[bool, str]:
        png = await self.capture()
        jpeg = encode_jpeg(png)
        reply = await self.ask([
            {"role": "system", "content": VERIFY_PROMPT},
            {"role": "user", "content": [
                {"type": "text", "text": f"目标：{goal}\n请核验截图。"},
                {"type": "image_url", "image_url": {"url": _data_url(jpeg)}},
            ]},
        ])
        start = reply.find("{")
        if start >= 0:
            try:
                payload, _ = json.JSONDecoder().raw_decode(reply[start:])
                return bool(payload.get("done")), str(payload.get("reason", ""))[:200]
            except ValueError:
                pass
        return False, "核验结果无法解析"

    @staticmethod
    def _step(index: int, thought: str, action: dict, result: str, changed: bool) -> dict:
        return {
            "index": index,
            "thought": thought,
            "action": action,
            "result": result,
            "changed": bool(changed),
            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }


async def _emit(callback, step: dict) -> None:
    if callback is None:
        return
    outcome = callback(step)
    if asyncio.iscoroutine(outcome):
        await outcome


_VISION_CLIENT: AsyncOpenAI | None = None


def _vision_client(config: dict) -> AsyncOpenAI:
    global _VISION_CLIENT
    if _VISION_CLIENT is None:
        _VISION_CLIENT = AsyncOpenAI(
            api_key=config["api_key"], base_url=config["base_url"], timeout=60, max_retries=0
        )
    return _VISION_CLIENT


def make_ask():
    config = vision_config()
    if not config["configured"]:
        raise PhoneAgentError("未配置视觉模型密钥，请设置 PHONE_VISION_API_KEY")
    client = _vision_client(config)

    async def ask(messages: list[dict]) -> str:
        try:
            response = await client.chat.completions.create(
                model=config["model"],
                messages=messages,
                max_tokens=600,
                temperature=0.1,
            )
        except Exception as error:
            raise PhoneAgentError(f"视觉模型调用失败：{type(error).__name__}") from error
        content = response.choices[0].message.content
        if not isinstance(content, str) or not content.strip():
            raise PhoneAgentError("视觉模型未返回内容")
        return content.strip()

    return ask
