"""轻量 Markdown -> Word(.docx) 转换器。

支持元素：# 标题分级、有序/无序列表（含一级嵌套）、| 表格 |
（需 |---| 分隔行）、``` 代码块（等宽+灰底）、> 引用块、
--- 分隔线、行内 **粗体** / *斜体* / `代码`。

用于「文档模式」：AI 生成 Markdown 文档后转成可下载的 .docx。
"""
from __future__ import annotations

import io
import re

from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

_CODE_BG = "F2F2F2"
_MONO_FONT = "Consolas"
_INLINE_RE = re.compile(r"(\*\*.+?\*\*|\*[^*\n]+?\*|`[^`\n]+?`)")
_HEADING_RE = re.compile(r"^(#{1,9})\s+(.*)$")
_UL_RE = re.compile(r"^(\s*)[-*]\s+(.*)$")
_OL_RE = re.compile(r"^(\s*)(\d+)[.、]\s+(.*)$")
_TABLE_SEP_RE = re.compile(r"^\|?[\s:|-]+\|?$")
_HR_RE = re.compile(r"^(---+|\*\*\*+|___+)\s*$")


def _set_shading(pr_element, fill_hex: str) -> None:
    """给段落 pPr 或单元格 tcPr 追加灰底 shading。"""
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    pr_element.append(shd)


def _add_inline_runs(paragraph, text: str) -> None:
    """把含行内格式的文本拆成带格式的 Run。"""
    for part in _INLINE_RE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            run = paragraph.add_run(part[2:-2])
            run.bold = True
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            run = paragraph.add_run(part[1:-1])
            run.font.name = _MONO_FONT
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            run = paragraph.add_run(part[1:-1])
            run.italic = True
        else:
            paragraph.add_run(part)


def _add_code_block(doc: Document, code_lines: list[str]) -> None:
    p = doc.add_paragraph()
    _set_shading(p._p.get_or_add_pPr(), _CODE_BG)
    for i, line in enumerate(code_lines):
        run = p.add_run(line)
        run.font.name = _MONO_FONT
        run.font.size = Pt(9)
        if i < len(code_lines) - 1:
            run.add_break(WD_BREAK.LINE)


def _split_table_row(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def _is_table_separator(line: str) -> bool:
    stripped = line.strip()
    if "|" not in stripped and "-" not in stripped:
        return False
    body = stripped.strip("|")
    return bool(body) and re.fullmatch(r"[\s:|-]+", body) and "-" in body


def _add_table(doc: Document, rows: list[list[str]]) -> None:
    if not rows:
        return
    cols = max(len(r) for r in rows)
    table = doc.add_table(rows=len(rows), cols=cols)
    try:
        table.style = "Table Grid"
    except KeyError:
        pass
    for r_idx, row in enumerate(rows):
        for c_idx in range(cols):
            cell = table.rows[r_idx].cells[c_idx]
            cell_par = cell.paragraphs[0]
            text = row[c_idx] if c_idx < len(row) else ""
            _add_inline_runs(cell_par, text)
            if r_idx == 0:  # 表头加粗
                for run in cell_par.runs:
                    run.bold = True


def _add_quote(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(0.4)
    run = p.add_run(text)
    run.italic = True


def clean_doc_markdown(text: str) -> str:
    """保守裁剪开头寒暄：首行非结构元素且其后存在 # 标题时，
    只丢弃第一个标题/空行之前的内容。"""
    lines = text.strip().splitlines()
    if not lines:
        return text
    first = lines[0].strip()
    structural = first.startswith(("#", "```", ">", "|", "-", "*")) or _OL_RE.match(first)
    if structural:
        return "\n".join(lines).strip() + "\n"
    for idx in range(1, len(lines)):
        if lines[idx].lstrip().startswith("#"):
            return "\n".join(lines[idx:]).strip() + "\n"
    return text.strip() + "\n"


def _parse_and_fill(doc: Document, md: str) -> None:
    lines = md.splitlines()
    i = 0
    n = len(lines)
    while i < n:
        raw = lines[i]
        line = raw.rstrip()
        stripped = line.strip()

        # 代码块
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            code_lines: list[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i].rstrip())
                i += 1
            i += 1  # 跳过结束 ```
            if lang:
                note = doc.add_paragraph()
                r = note.add_run(f"[{lang}]")
                r.font.name = _MONO_FONT
                r.font.size = Pt(8)
                r.italic = True
            if code_lines:
                _add_code_block(doc, code_lines)
            continue

        # 空行
        if not stripped:
            i += 1
            continue

        # 标题
        m = _HEADING_RE.match(stripped)
        if m:
            doc.add_heading(m.group(2).strip(), level=min(len(m.group(1)), 9))
            i += 1
            continue

        # 分隔线
        if _HR_RE.match(stripped):
            i += 1
            continue

        # 表格：当前行含 | 且下一行是分隔行
        if "|" in stripped and i + 1 < n and _is_table_separator(lines[i + 1]):
            rows = [_split_table_row(stripped)]
            i += 2
            while i < n and "|" in lines[i] and lines[i].strip():
                rows.append(_split_table_row(lines[i]))
                i += 1
            _add_table(doc, rows)
            continue

        # 引用块
        if stripped.startswith(">"):
            quote_lines = []
            while i < n and lines[i].strip().startswith(">"):
                quote_lines.append(lines[i].strip()[1:].strip())
                i += 1
            _add_quote(doc, " ".join(q for q in quote_lines if q))
            continue

        # 无序列表
        m = _UL_RE.match(line)
        if m:
            indent = len(m.group(1))
            style = "List Bullet 2" if indent >= 2 else "List Bullet"
            try:
                p = doc.add_paragraph(style=style)
            except KeyError:
                p = doc.add_paragraph(style="List Bullet")
            _add_inline_runs(p, m.group(2))
            i += 1
            continue

        # 有序列表
        m = _OL_RE.match(line)
        if m:
            p = doc.add_paragraph(style="List Number")
            _add_inline_runs(p, m.group(3))
            i += 1
            continue

        # 普通段落
        p = doc.add_paragraph()
        _add_inline_runs(p, stripped)
        i += 1


def markdown_to_docx(markdown: str, filename_hint: str | None = None) -> bytes:
    """把 Markdown 文本转换为 .docx 字节流。

    filename_hint 仅用于未来模板/标题扩展，当前未使用。
    """
    doc = Document()
    # 中文正文字体（西文用默认，中文指定）
    try:
        normal = doc.styles["Normal"]
        normal.font.name = _MONO_FONT  # 占位，下一行设置东亚字体
        normal.font.name = "Calibri"
        normal.element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
        normal.font.size = Pt(10.5)
    except Exception:
        pass
    _parse_and_fill(doc, clean_doc_markdown(markdown or ""))
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
