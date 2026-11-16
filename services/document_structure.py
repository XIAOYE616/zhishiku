"""把文档解析成带结构的块(标题/段落/表格/代码/对话轮)。

与 ``services/document_parser.py`` 的区别:那里只返回一整段纯文本,
这里保留标题层级、页码和表格边界,供 ``services/chunking.py`` 做结构感知切分。

旧函数保持不动,新的块解析器按需调用,调用方可以逐步迁移。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from io import BytesIO

import os
MAX_PDF_PAGES = int(os.getenv('KNOWLEDGE_MAX_OCR_PAGES', '200'))
MAX_TOTAL_PDF_PAGES = int(os.getenv('KNOWLEDGE_MAX_PDF_PAGES', '500'))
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


def blocks_from_pdf(content: bytes, checkpoint_dir=None) -> list[Block]:
    from pypdf import PdfReader
    from pathlib import Path
    from dataclasses import asdict
    import json
    reader=PdfReader(BytesIO(content))
    if reader.is_encrypted: raise ValueError("暂不支持加密PDF")
    if len(reader.pages)>MAX_TOTAL_PDF_PAGES: raise ValueError(f"PDF最多支持{MAX_TOTAL_PDF_PAGES}页，请拆分上传")
    cache=Path(checkpoint_dir) if checkpoint_dir else None
    if cache: cache.mkdir(parents=True,exist_ok=True)
    result,ocr_count=[],0
    raster=None
    try:
        for number,page in enumerate(reader.pages,start=1):
            saved=cache/f"page-{number}.json" if cache else None
            if saved and saved.is_file():
                entry=json.loads(saved.read_text(encoding='utf-8'))
            else:
                try:
                    text=page.extract_text() or ''
                    is_blank=not text.strip() and page.get_contents() is None
                    is_ocr=not text.strip() and not is_blank
                    if is_ocr:
                        if ocr_count>=MAX_PDF_PAGES: raise ValueError(f"需OCR的页面超过{MAX_PDF_PAGES}页，请拆分上传")
                        if raster is None:
                            import fitz
                            raster=fitz.open(stream=content,filetype='pdf')
                        from services.ocr import extract_text_from_image
                        text=extract_text_from_image(raster[number-1].get_pixmap(dpi=150,alpha=False).tobytes('png'))
                    blocks=blocks_from_text(text)
                    for block in blocks: block.page_no=number
                    if not is_blank and not any(block.text.strip() for block in blocks):
                        raise ValueError("没有提取到文本；请检查是否空白页或图片清晰度")
                    entry={'ocr':is_ocr,'blocks':[asdict(block) for block in blocks]}
                    if saved:
                        temporary=saved.with_suffix('.tmp');temporary.write_text(json.dumps(entry,ensure_ascii=False),encoding='utf-8');temporary.replace(saved)
                except Exception as error:
                    raise ValueError(f"PDF第{number}页处理失败：{error}") from error
            ocr_count+=int(entry['ocr'])
            if ocr_count>MAX_PDF_PAGES: raise ValueError(f"需OCR的页面超过{MAX_PDF_PAGES}页，请拆分上传")
            result.extend(Block(**block) for block in entry['blocks'])
        return result
    finally:
        if raster is not None: raster.close()


def _scanned_pdf_blocks(content):
    return blocks_from_pdf(content)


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
