"""把结构块切成可检索、可溯源的文本块。

与旧的 ``utils/text_splitter.py`` 相比:

* 不再从整段纯文本里硬切 500 字,而是沿着标题/段落/表格边界切;
* 每个块记录 ``heading_path``、``page_no``、在原文中的字符区间;
* 送给 Embedding 的文本带「文档名 › 章节」前缀(上下文检索),
  但入库的 ``text`` 仍是原文,引用时不会把前缀显示给用户。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from services.context_compressor import estimate_tokens
from services.document_structure import (
    CODE,
    HEADING,
    TABLE,
    TURN,
    Block,
)

TARGET_CHARS = 380
MAX_CHARS = 520
OVERLAP_CHARS = 60
ROLE_LABELS = {
    "user": "用户",
    "assistant": "AI",
    "system": "系统",
    "tool": "工具",
}


@dataclass
class Chunk:
    text: str
    embed_text: str
    heading_path: str
    page_no: int | None
    char_start: int
    char_end: int
    index: int
    token_count: int


def block_text(block: Block) -> str:
    """块进入正文时的呈现形式。"""
    body = block.text.strip()
    if block.kind == TURN:
        label = ROLE_LABELS.get(block.role, block.role or "对话")
        return f"{label}:{body}"
    if block.kind == CODE:
        return body
    return body


def chunk_blocks(
    blocks: list[Block],
    doc_title: str = "",
    target: int = TARGET_CHARS,
    max_chars: int = MAX_CHARS,
    overlap: int = OVERLAP_CHARS,
) -> list[Chunk]:
    if not blocks:
        return []

    chunks: list[Chunk] = []
    stack: list[tuple[int, str]] = []
    buf: list[tuple[str, int, int, int | None]] = []   # text, start, end, page
    buf_len = 0
    cursor = 0
    pending_seed: tuple[str, int, int, int | None] | None = None

    def heading_path() -> str:
        return " › ".join(text for _level, text in stack)

    def emit(text: str, start: int, end: int, page: int | None) -> None:
        title = doc_title.strip()
        path = heading_path()
        header = " › ".join(bit for bit in (title, path) if bit)
        embed_text = f"《{header}》\n{text}" if header else text
        chunks.append(
            Chunk(
                text=text.strip(),
                embed_text=embed_text,
                heading_path=path,
                page_no=page,
                char_start=start,
                char_end=end,
                index=len(chunks),
                token_count=estimate_tokens(text),
            )
        )

    def flush(seed: bool = True) -> None:
        nonlocal buf, buf_len, pending_seed
        if not buf:
            return
        parts = [item[0] for item in buf]
        text = "\n".join(parts).strip()
        if text:
            emit(text, buf[0][1], buf[-1][2], buf[-1][3])
        if seed and overlap > 0:
            tail = _tail(text, overlap)
            if tail:
                tail_len = len(tail)
                last_end = buf[-1][2]
                pending_seed = (tail, max(0, last_end - tail_len), last_end, buf[-1][3])
        buf = []
        buf_len = 0

    for block in blocks:
        block_len = len(block.text or "")

        if block.kind == HEADING:
            flush(seed=False)
            level = block.level or 1
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, block.text.strip()))
            cursor += block_len + 1
            pending_seed = None
            continue

        body = block_text(block)
        if not body:
            continue

        start = cursor
        end = start + len(body)
        cursor = end + 1

        if len(body) > max_chars:
            flush(seed=False)
            for piece in _split_oversized(body, max_chars):
                emit(piece, start, start + len(piece), block.page_no)
            pending_seed = None
            continue

        if pending_seed is not None:
            seed_text, seed_start, seed_end, seed_page = pending_seed
            buf.append((seed_text, seed_start, seed_end, seed_page))
            buf_len = len(seed_text)
            pending_seed = None

        if buf and buf_len + len(body) > target:
            flush(seed=True)
            if pending_seed is not None:
                seed_text, seed_start, seed_end, seed_page = pending_seed
                buf.append((seed_text, seed_start, seed_end, seed_page))
                buf_len = len(seed_text)
                pending_seed = None

        buf.append((body, start, end, block.page_no))
        buf_len += len(body)

    flush(seed=False)
    return chunks


def _tail(text: str, limit: int) -> str:
    """取末尾一到两句作为重叠内容,尽量落在句号后。"""
    if len(text) <= limit:
        return text
    tail = text[-limit:]
    match = re.search(r"[。！？；!?;\n]", tail)
    if match and match.end() < len(tail) - 4:
        tail = tail[match.end():]
    return tail.strip()


def _split_oversized(text: str, limit: int) -> list[str]:
    pieces: list[str] = []
    buf = ""
    for sentence in re.split(r"(?<=[。！？；!?;\n])", text):
        if not sentence:
            continue
        if len(sentence) > limit:
            if buf.strip():
                pieces.append(buf.strip())
                buf = ""
            for start in range(0, len(sentence), limit):
                pieces.append(sentence[start:start + limit].strip())
            continue
        if buf and len(buf) + len(sentence) > limit:
            pieces.append(buf.strip())
            buf = ""
        buf += sentence
    if buf.strip():
        pieces.append(buf.strip())
    return [piece for piece in pieces if piece]
