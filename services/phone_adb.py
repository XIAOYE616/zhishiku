"""ADB transport for the phone workbench.

Commands are executed without a local shell. Only the remote ``input text``
payload is shell-quoted, because adb joins its arguments into one remote
command line.
"""
import asyncio
import base64
import os
import re
import shlex

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
ASCII_MAX = 0x7E

KEYCODES = {
    "back": 4,
    "home": 3,
    "recents": 187,
    "enter": 66,
    "delete": 67,
    "tab": 61,
    "esc": 111,
    "space": 62,
    "volume_up": 24,
    "volume_down": 25,
    "power": 26,
}


class AdbError(RuntimeError):
    """The local adb binary or the phone rejected the request."""


class PhoneInputError(ValueError):
    """The requested input cannot be produced by the current controller."""


def adb_binary() -> str:
    return os.getenv("PHONE_ADB_PATH", "").strip() or "adb"


async def _run(args: list[str], *, timeout: float = 20, binary: bool = False):
    try:
        process = await asyncio.create_subprocess_exec(
            adb_binary(),
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as error:
        raise AdbError("未找到 adb，请安装 platform-tools 并配置 PHONE_ADB_PATH") from error
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout)
    except asyncio.TimeoutError as error:
        process.kill()
        await process.wait()
        raise AdbError("adb 命令超时，请检查手机连接") from error
    if process.returncode != 0:
        detail = stderr.decode("utf-8", "replace").strip() or "adb 返回非零状态"
        raise AdbError(_sanitize(detail))
    return stdout if binary else stdout.decode("utf-8", "replace")


def _sanitize(text: str) -> str:
    return text.splitlines()[0][:200] if text else "adb 执行失败"


def _serial_args(serial: str | None) -> list[str]:
    return ["-s", serial] if serial else []


def require_ascii(text: str) -> str:
    if any(ord(char) > ASCII_MAX for char in text):
        raise PhoneInputError("ADB 文本输入只支持可打印 ASCII，中文请安装 ADBKeyboard")
    return text


def shell_text(text: str) -> str:
    """Quote a payload for the remote shell; spaces must be sent as ``%s``."""
    return shlex.quote(require_ascii(text).replace(" ", "%s"))


async def devices() -> list[dict]:
    output = await _run(["devices", "-l"], timeout=10)
    result = []
    for line in output.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2 or parts[0].startswith("*"):
            continue
        entry = {"serial": parts[0], "state": parts[1], "model": None}
        for token in parts[2:]:
            if token.startswith("model:"):
                entry["model"] = token.split(":", 1)[1]
        result.append(entry)
    return result


async def screenshot(serial: str | None = None, *, timeout: float = 20) -> bytes:
    content = await _run(
        [*_serial_args(serial), "exec-out", "screencap", "-p"],
        timeout=timeout,
        binary=True,
    )
    if not content.startswith(PNG_SIGNATURE):
        raise AdbError("截图格式异常，请确认手机已解锁并授权调试")
    return content


async def screen_size(serial: str | None = None) -> tuple[int, int]:
    output = await _run([*_serial_args(serial), "shell", "wm", "size"], timeout=10)
    match = re.search(r"(\d+)x(\d+)", output)
    if not match:
        raise AdbError("无法读取手机分辨率")
    return int(match.group(1)), int(match.group(2))


async def tap(serial: str | None, x: int, y: int) -> None:
    await _run([*_serial_args(serial), "shell", "input", "tap", str(x), str(y)])


async def swipe(serial: str | None, x1: int, y1: int, x2: int, y2: int, duration_ms: int) -> None:
    await _run(
        [*_serial_args(serial), "shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), str(duration_ms)],
        timeout=30,
    )


async def key(serial: str | None, name: str) -> None:
    code = KEYCODES.get(name)
    if code is None:
        raise PhoneInputError(f"不支持的按键：{name}")
    await _run([*_serial_args(serial), "shell", "input", "keyevent", str(code)])


async def type_ascii(serial: str | None, text: str) -> None:
    await _run([*_serial_args(serial), "shell", "input", "text", shell_text(text)])


_ADB_KEYBOARD_CACHE: dict[str, tuple[float, bool]] = {}


async def has_adb_keyboard(serial: str | None) -> bool:
    key = serial or "default"
    now = asyncio.get_running_loop().time()
    cached = _ADB_KEYBOARD_CACHE.get(key)
    if cached and now - cached[0] < 60:
        return cached[1]
    try:
        output = await _run([*_serial_args(serial), "shell", "ime", "list", "-s"], timeout=10)
        present = "adbkeyboard" in output.lower()
    except AdbError:
        present = False
    _ADB_KEYBOARD_CACHE[key] = (now, present)
    return present


async def type_unicode(serial: str | None, text: str) -> None:
    """Unicode input through the optional ADBKeyboard IME (no root needed)."""
    if not await has_adb_keyboard(serial):
        raise PhoneInputError(
            "中文输入需要先在手机安装 ADBKeyboard 并切换为当前输入法；"
            "或把控制器切到 ADB 后重试"
        )
    payload = base64.b64encode(text.encode("utf-8")).decode("ascii")
    await _run(
        [*_serial_args(serial), "shell", "am", "broadcast", "-a", "ADB_INPUT_B64", "--es", "msg", payload],
        timeout=20,
    )


async def input_text(serial: str | None, text: str) -> None:
    if text.isascii():
        await type_ascii(serial, text)
    else:
        await type_unicode(serial, text)
