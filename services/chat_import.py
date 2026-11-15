"""解析本机上的聊天记录文件,转成统一的会话/轮次结构。

支持的目标格式:

1. **JSON** —— ChatGPT 的 ``conversations.json``、豆包类导出、以及任何
   "消息列表"结构的 JSON(自动嗅探,不依赖某一家的私有字段名);
2. **纯文本** —— 从豆包/微信里复制出来的对话,带 ``用户:`` / ``豆包:`` 之类角色行;
3. **HTML** —— 分享页另存为网页,剥标签后按纯文本规则解析。

解析器只负责"读成结构",不碰数据库。
"""
from __future__ import annotations

import html as html_module
import json
import re
from dataclasses import dataclass, field

ROLE_USER = "user"
ROLE_ASSISTANT = "assistant"
ROLE_SYSTEM = "system"

ROLE_ALIASES = {
    "user": ROLE_USER, "用户": ROLE_USER, "我": ROLE_USER, "you": ROLE_USER,
    "human": ROLE_USER, "提问": ROLE_USER, "q": ROLE_USER,
    "assistant": ROLE_ASSISTANT, "ai": ROLE_ASSISTANT, "豆包": ROLE_ASSISTANT,
    "doubao": ROLE_ASSISTANT, "gpt": ROLE_ASSISTANT, "chatgpt": ROLE_ASSISTANT,
    "bot": ROLE_ASSISTANT, "model": ROLE_ASSISTANT, "回答": ROLE_ASSISTANT,
    "a": ROLE_ASSISTANT,
    "system": ROLE_SYSTEM, "系统": ROLE_SYSTEM,
}

ROLE_LABELS = {ROLE_USER: "用户", ROLE_ASSISTANT: "豆包", ROLE_SYSTEM: "系统"}

ROLE_LINE = re.compile(
    r"^\s*(?:\*\*)?\s*([^\s:：\[\]]{1,12})\s*(?:\*\*)?\s*[:：]\s*(.*)$"
)
TIMESTAMP = re.compile(
    r"(?P<ts>\d{4}-\d{1,2}-\d{1,2}[ T]\d{1,2}:\d{2}(?::\d{2})?|"
    r"\d{1,2}:\d{2}(?::\d{2})?)"
)
ROLE_KEYS = ("role", "author", "speaker", "from", "sender")
TEXT_KEYS = ("content", "text", "message", "parts", "value")


@dataclass
class ChatTurn:
    role: str
    text: str
    ts: str = ""


@dataclass
class ChatConversation:
    title: str = ""
    turns: list[ChatTurn] = field(default_factory=list)

    @property
    def started_at(self) -> str:
        for turn in self.turns:
            if turn.ts:
                return turn.ts
        return ""

    @property
    def ended_at(self) -> str:
        for turn in reversed(self.turns):
            if turn.ts:
                return turn.ts
        return ""

    def plain_title(self) -> str:
        if self.title.strip():
            return self.title.strip()[:80]
        for turn in self.turns:
            if turn.role == ROLE_USER and turn.text.strip():
                return turn.text.strip().splitlines()[0][:40]
        return "聊天记录"


def parse_chat(content: bytes, filename: str = "") -> list[ChatConversation]:
    """按扩展名/内容嗅探格式,返回会话列表(通常只有一个)。"""
    if b"\x00" in content[:4096]:
        return []          # 二进制文件,不是聊天记录
    text = _decode(content)
    name = (filename or "").lower()
    suffix = name.rsplit(".", 1)[-1] if "." in name else ""

    conversations: list[ChatConversation] = []
    if suffix == "json" or text.lstrip().startswith(("{", "[")):
        try:
            conversations = parse_json_chat(text)
        except json.JSONDecodeError:
            conversations = []
    elif suffix in {"html", "htm"} or re.search(r"</(p|div|br)>", text, re.IGNORECASE):
        conversations = parse_text_chat(_strip_html(text))
    else:
        conversations = parse_text_chat(text)

    conversations = [conv for conv in conversations if conv.turns]
    for conv in conversations:
        if not conv.title:
            conv.title = conv.plain_title()
    return conversations


def _decode(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def _strip_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?</\1>", "", text)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    return html_module.unescape(text)


# --------------------------------------------------------------------------
# 纯文本
# --------------------------------------------------------------------------
LEADING_BRACKET_TIME = re.compile(r"^\s*\[[^\]]{1,40}\]\s*")
LEADING_FULL_TIME = re.compile(
    r"^\s*\d{4}[-/]\d{1,2}[-/]\d{1,2}[ T]\d{1,2}:\d{2}(?::\d{2})?\s*"
)
LEADING_CLOCK = re.compile(r"^\s*\d{1,2}:\d{2}(?::\d{2})?\s*")


def _strip_leading_time(line: str) -> str:
    """``[2026-11-13 20:01] 用户: …`` 这类前缀挡在角色前面,先剥掉再看。"""
    probe = LEADING_BRACKET_TIME.sub("", line)
    probe = LEADING_FULL_TIME.sub("", probe)
    probe = LEADING_CLOCK.sub("", probe)
    return probe


def parse_text_chat(text: str, title: str = "") -> list[ChatConversation]:
    turns: list[ChatTurn] = []
    current: ChatTurn | None = None

    for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#") and not turns:
            title = title or line.lstrip("#").strip()
            continue

        match = ROLE_LINE.match(_strip_leading_time(line))
        role = None
        body = line
        if match:
            candidate = match.group(1).strip().strip("*").strip()
            role = ROLE_ALIASES.get(candidate.lower())
            if role is not None:
                body = match.group(2).strip()

        ts_match = TIMESTAMP.search(line)
        ts = ts_match.group("ts") if ts_match else ""

        if role is not None:
            if current is not None and current.text.strip():
                turns.append(current)
            current = ChatTurn(role=role, text=body, ts=ts)
            continue

        if current is None:
            current = ChatTurn(role=ROLE_USER, text=line, ts=ts)
        else:
            current.text = f"{current.text}\n{line}".strip()
            if not current.ts and ts:
                current.ts = ts

    if current is not None and current.text.strip():
        turns.append(current)

    return [ChatConversation(title=title, turns=turns)] if turns else []


# --------------------------------------------------------------------------
# JSON
# --------------------------------------------------------------------------
def parse_json_chat(text: str) -> list[ChatConversation]:
    data = json.loads(text)

    conversations = _from_chatgpt_export(data)
    if conversations:
        return conversations

    conversations = _from_explicit_shape(data)
    if conversations:
        return conversations

    conversations = _from_generic_scan(data)
    return conversations


def _from_chatgpt_export(data) -> list[ChatConversation]:
    """ChatGPT 的 conversations.json:title + mapping{id: {message: ...}}。"""
    items = data if isinstance(data, list) else [data]
    results: list[ChatConversation] = []

    for item in items:
        if not isinstance(item, dict):
            continue
        mapping = item.get("mapping")
        if not isinstance(mapping, dict):
            continue
        nodes = []
        for node in mapping.values():
            if not isinstance(node, dict):
                continue
            message = node.get("message")
            if not isinstance(message, dict):
                continue
            nodes.append(message)
        if not nodes:
            continue
        nodes.sort(key=lambda message: message.get("create_time") or 0)
        turns = []
        for message in nodes:
            role = _role_of(message)
            content = _text_of(message.get("content"))
            if role is None or not content.strip():
                continue
            turns.append(ChatTurn(role=role, text=content.strip(), ts=_fmt_ts(message.get("create_time"))))
        if turns:
            results.append(ChatConversation(title=str(item.get("title") or ""), turns=turns))
    return results


def _from_explicit_shape(data) -> list[ChatConversation]:
    items = data if isinstance(data, list) else [data]
    results: list[ChatConversation] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        for key in ("conversations", "sessions", "chats"):
            if isinstance(item.get(key), list):
                return _from_explicit_shape(item[key])
        messages = None
        for key in ("messages", "turns", "history", "data"):
            if isinstance(item.get(key), list):
                messages = item[key]
                break
        if messages is None and isinstance(item.get("message"), dict):
            messages = [item]
        if messages is None:
            # 有的导出把消息直接放在一个 list 里
            messages = [item]
        turns = _turns_from_messages(messages)
        if turns:
            results.append(ChatConversation(title=str(item.get("title") or item.get("name") or ""), turns=turns))
    return results


def _from_generic_scan(data) -> list[ChatConversation]:
    """兜底:在任意 JSON 结构里找"像消息列表"的数组。"""
    found: list[list[dict]] = []

    def walk(node, depth=0):
        if depth > 8:
            return
        if isinstance(node, list) and len(node) >= 2 and all(isinstance(x, dict) for x in node[:5]):
            score = sum(
                1 for item in node[:8]
                if _role_of(item) is not None and _text_of(_pick(item, TEXT_KEYS))
            )
            if score >= 2:
                found.append(node)
                return
        if isinstance(node, dict):
            for value in node.values():
                walk(value, depth + 1)
        elif isinstance(node, list):
            for value in node:
                walk(value, depth + 1)

    walk(data)
    results = []
    for messages in found:
        turns = _turns_from_messages(messages)
        if turns:
            results.append(ChatConversation(title="", turns=turns))
    return results


def _turns_from_messages(messages: list) -> list[ChatTurn]:
    turns: list[ChatTurn] = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        role = _role_of(message)
        content = _text_of(_pick(message, TEXT_KEYS))
        if role is None or not content or not content.strip():
            continue
        turns.append(ChatTurn(role=role, text=content.strip(), ts=_fmt_ts(
            message.get("create_time") or message.get("timestamp") or message.get("time")
        )))
    return turns


def _pick(message: dict, keys):
    for key in keys:
        if key in message and message[key] not in (None, "", []):
            return message[key]
    return ""


def _role_of(message: dict) -> str | None:
    for key in ROLE_KEYS:
        value = message.get(key)
        if isinstance(value, dict):
            value = value.get("role") or value.get("name")
        if isinstance(value, str):
            role = ROLE_ALIASES.get(value.strip().lower())
            if role is not None:
                return role
    return None


def _text_of(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                parts.append(_text_of(item.get("text") or item.get("content") or ""))
        return "\n".join(part for part in parts if part)
    if isinstance(value, dict):
        if "parts" in value:
            return _text_of(value["parts"])
        for key in ("text", "content", "value"):
            if key in value:
                return _text_of(value[key])
    return ""


def _fmt_ts(value) -> str:
    if isinstance(value, (int, float)) and value > 0:
        from datetime import datetime
        try:
            return datetime.fromtimestamp(float(value)).strftime("%Y-%m-%d %H:%M")
        except (OSError, ValueError):
            return ""
    if isinstance(value, str):
        match = TIMESTAMP.search(value)
        return match.group("ts") if match else ""
    return ""


def to_markdown(conversation: ChatConversation, source: str = "豆包") -> str:
    """把会话写成一份可入库的 Markdown 资料。"""
    title = conversation.plain_title().splitlines()[0][:80]
    lines = [f"# {source}会话:{title}", ""]
    span = conversation.started_at
    if conversation.ended_at and conversation.ended_at != span:
        span = f"{span} ~ {conversation.ended_at}" if span else conversation.ended_at
    summary_bits = [f"来源:{source}", f"共 {len(conversation.turns)} 轮"]
    if span:
        summary_bits.append(f"时间:{span}")
    lines.append(" · ".join(summary_bits))
    lines.append("")

    for turn in conversation.turns:
        label = ROLE_LABELS.get(turn.role, turn.role)
        stamp = f"({turn.ts})" if turn.ts else ""
        lines.append(f"**{label}**{stamp}")
        lines.append("")
        body = turn.text.strip()
        if body:
            lines.append(body)
            lines.append("")

    return "\n".join(lines).strip() + "\n"
