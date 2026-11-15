"""把文档解析成带结构的块(标题/段落/表格/代码/对话轮)。

与 ``services/document_parser.py`` 的区别:那里只返回一整段纯文本,
这里保留标题层级、页码和表格边界,供 ``services/chunking.py`` 做结构感知切分。

旧函数保持不动,新的块解析器按需调用,调用方可以逐步迁移。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from io import BytesIO

MAX_PDF_PAGES = 20
MIN_PDF_TEXT_LENGTH = 50

HEADING = "heading"
PARAGRAPH = "paragraph"
TABLE = "table"
CODE = "code"
TURN = "turn"

MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
MD_FENCE = re.compile(r"^(```|~~~)")
DOCX_HEADING_STYLE = re.compile(r"^(?:Heading|标题)\s*([1-9])$", re.IGNORECASE)
NUMBERED_HEADING = re.compile(
    r"^(?:第[一二三四五六七八九十百]+[章节部分篇]|[一二三四五六七八九十]+[、.]|"
    r"\d+(?:\.\d+){0,3}[、.\s])\s*\S"
)


@dataclass
class Block:
    """文档中的一个结构单元。"""

    kind: str
    text: str
    level: int = 0
    page_no: int | None = None
    role: str = ""          # turn 专用:user / assistant / system
    ts: str = ""            # turn 专用:ISO 或原文时间
    extra: dict = field(default_factory=dict)

    def plain(self) -> str:
        return self.text.strip()


def _looks_like_markdown(text: str) -> bool:
    """标题行或围栏代码块占比够高,才按 Markdown 处理。"""
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return False
    hits = sum(1 for line in lines if MD_HEADING.match(line) or MD_FENCE.match(line))
    return hits >= 2 and hits / len(lines) >= 0.02


def blocks_from_text(text: str) -> list[Block]:
    """纯文本 / Markdown -> 块列表。"""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return []

    markdown = _looks_like_markdown(text)
    blocks: list[Block] = []
    buf: list[str] = []
    in_fence = False
    fence_lines: list[str] = []

    def flush() -> None:
        if not buf:
            return
        body = "\n".join(buf).strip()
        if body:
            blocks.append(Block(PARAGRAPH, body))
        buf.clear()

    for raw_line in text.split("\n"):
        line = raw_line.rstrip()

        if markdown and MD_FENCE.match(line.strip()):
            if in_fence:
                fence_lines.append(line)
                flush()
                blocks.append(Block(CODE, "\n".join(fence_lines).strip()))
                fence_lines = []
                in_fence = False
            else:
                flush()
                in_fence = True
                fence_lines = [line]
            continue

        if in_fence:
            fence_lines.append(line)
            continue

        if not line.strip():
            flush()
            continue

        match = MD_HEADING.match(line) if markdown else None
        if match:
            flush()
            blocks.append(Block(HEADING, match.group(2).strip(), level=len(match.group(1))))
            continue

        # 没有 Markdown 标记时,用"短行 + 编号/章标题"做保守猜测
        stripped = line.strip()
        if (
            not markdown
            and len(stripped) <= 40
            and (NUMBERED_HEADING.match(stripped) or _short_title(stripped))
        ):
            flush()
            level = 1 if re.match(r"^第[一二三四五六七八九十百]+[章节部分篇]", stripped) else 2
            blocks.append(Block(HEADING, stripped, level=level))
            continue

        buf.append(line)

    if in_fence and fence_lines:
        blocks.append(Block(CODE, "\n".join(fence_lines).strip()))
    flush()
    return blocks


def _short_title(text: str) -> bool:
    """很像小标题的短行:没有句末标点,也不是列表项。"""
    if not (4 <= len(text) <= 24):
        return False
    if text[-1] in "。！？；,，.!?;":
        return False
    if text[0] in "-*+>|" or text.startswith(("（", "(", "[")):
        return False
    return not re.search(r"[，,。；;：:]", text)


def blocks_from_docx(content: bytes) -> list[Block]:
    """Word -> 块列表:识别标题样式、表格转行块。"""
    from docx import Document

    document = Document(BytesIO(content))
    blocks: list[Block] = []

    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        style_name = (paragraph.style.name if paragraph.style is not None else "") or ""
        match = DOCX_HEADING_STYLE.match(style_name.strip())
        if match:
            blocks.append(Block(HEADING, text, level=int(match.group(1))))
        else:
            blocks.append(Block(PARAGRAPH, text))

    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                blocks.append(Block(TABLE, " | ".join(cells)))

    return blocks


def blocks_from_pdf(content: bytes) -> list[Block]:
    """PDF -> 按页的块列表;扫描件退回逐页 OCR。"""
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(content))
    if reader.is_encrypted:
        raise ValueError("暂不支持加密 PDF")

    pages = [(page.extract_text() or "").strip() for page in reader.pages]
    total = sum(len(text) for text in pages)
    if total >= MIN_PDF_TEXT_LENGTH:
        blocks: list[Block] = []
        for index, text in enumerate(pages, start=1):
            if not text:
                continue
            for block in blocks_from_text(text):
                block.page_no = index
                blocks.append(block)
        return blocks

    return _scanned_pdf_blocks(content)


def _scanned_pdf_blocks(content: bytes) -> list[Block]:
    import fitz

    from services.ocr import extract_text_from_image

    pdf = fitz.open(stream=content, filetype="pdf")
    try:
        if pdf.page_count > MAX_PDF_PAGES:
            raise ValueError(f"扫描 PDF 最多支持 {MAX_PDF_PAGES} 页")

        blocks: list[Block] = []
        for index, page in enumerate(pdf, start=1):
            pixmap = page.get_pixmap(dpi=150, alpha=False)
            text = extract_text_from_image(pixmap.tobytes("png"))
            if text.strip():
                blocks.append(Block(PARAGRAPH, text.strip(), page_no=index))
        return blocks
    finally:
        pdf.close()


def blocks_from_turns(turns: list[dict], max_turn_chars: int = 1200) -> list[Block]:
    """聊天轮次 -> 块列表。每条消息一个 turn 块,超长的按段切。"""
    blocks: list[Block] = []
    for turn in turns:
        role = (turn.get("role") or "unknown").strip()
        text = (turn.get("text") or "").strip()
        if not text:
            continue
        ts = str(turn.get("ts") or "")
        for piece in _split_long(text, max_turn_chars):
            blocks.append(Block(TURN, piece, role=role, ts=ts))
    return blocks


def _split_long(text: str, limit: int) -> list[str]:
    if len(text) <= limit:
        return [text]
    pieces: list[str] = []
    buf = ""
    for sentence in re.split(r"(?<=[。！？；!?;\n])", text):
        if not sentence:
            continue
        if buf and len(buf) + len(sentence) > limit:
            pieces.append(buf.strip())
            buf = ""
        buf += sentence
    if buf.strip():
        pieces.append(buf.strip())
    return pieces
