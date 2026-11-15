"""Validate editor JSON without trusting browser-produced HTML."""
import json
import re
from uuid import UUID, uuid4
from fastapi import HTTPException

NODE_TYPES = {"doc", "paragraph", "heading", "bulletList", "orderedList", "listItem", "taskList", "taskItem", "blockquote", "codeBlock", "text", "hardBreak", "horizontalRule"}
BLOCK_TYPES = NODE_TYPES - {"doc", "text", "hardBreak"}
MARK_TYPES = {"bold", "italic", "strike", "code", "link", "underline"}


def empty_body():
    return {"type": "doc", "content": [{"type": "paragraph", "attrs": {"blockId": str(uuid4())}}]}


def validate_body(body: dict) -> dict:
    try:
        size = len(json.dumps(body, ensure_ascii=False, allow_nan=False).encode())
    except (ValueError, TypeError, RecursionError, OverflowError) as error:
        raise HTTPException(422, "笔记结构过深或包含无效值") from error
    if size > 2_000_000:
        raise HTTPException(413, "单页内容不能超过 2MB，请拆分为子页面")
    seen = set()
    count = 0

    def node(value, depth=0):
        nonlocal count
        count += 1
        if depth > 30 or count > 20000 or not isinstance(value, dict) or value.get("type") not in NODE_TYPES:
            raise HTTPException(422, "笔记结构不受支持或层级过深")
        kind = value["type"]
        out = {"type": kind}
        attrs = value.get("attrs") or {}
        if not isinstance(attrs, dict):
            raise HTTPException(422, "笔记属性无效")
        clean = {}
        if kind in BLOCK_TYPES:
            bid = attrs.get("blockId")
            try:
                bid = str(UUID(str(bid)))
            except (ValueError, TypeError, AttributeError):
                bid = str(uuid4())
            if bid in seen:
                bid = str(uuid4())
            seen.add(bid)
            clean["blockId"] = bid
        if kind == "heading":
            try:
                clean["level"] = min(3, max(1, int(attrs.get("level", 1))))
            except (TypeError, ValueError, OverflowError):
                raise HTTPException(422, "标题级别无效")
        if kind == "orderedList":
            try:
                clean["start"] = max(1, int(attrs.get("start", 1)))
            except (TypeError, ValueError, OverflowError):
                raise HTTPException(422, "列表序号无效")
        if kind == "taskItem":
            clean["checked"] = bool(attrs.get("checked", False))
        if kind == "codeBlock":
            clean["language"] = str(attrs.get("language") or "")[:40]
        if clean:
            out["attrs"] = clean
        if kind == "text":
            if not isinstance(value.get("text"), str) or not value["text"]:
                raise HTTPException(422, "文本块内容无效")
            out["text"] = value["text"]
        marks = []
        raw_marks = value.get("marks") or []
        if not isinstance(raw_marks, list):
            raise HTTPException(422, "文本格式无效")
        for mark in raw_marks:
            if not isinstance(mark, dict) or mark.get("type") not in MARK_TYPES:
                continue
            item = {"type": mark["type"]}
            if mark["type"] == "link":
                link_attrs = mark.get("attrs") or {}
                if not isinstance(link_attrs, dict):
                    continue
                href = str(link_attrs.get("href", "")).strip()
                if not re.match(r"^(https?://|mailto:)", href, re.I):
                    continue
                item["attrs"] = {"href": href, "target": "_blank", "rel": "noopener noreferrer"}
            marks.append(item)
        if marks:
            out["marks"] = marks
        if "content" in value:
            if not isinstance(value["content"], list):
                raise HTTPException(422, "笔记内容结构无效")
            out["content"] = [node(child, depth + 1) for child in value["content"]]
        children = out.get("content", [])
        inline = {"text", "hardBreak"}
        if kind in {"paragraph", "heading"} and any(c["type"] not in inline for c in children):
            raise HTTPException(422, "文本块不能包含嵌套内容块")
        if kind == "codeBlock" and any(c["type"] != "text" for c in children):
            raise HTTPException(422, "代码块只能包含文本")
        if kind in {"text", "hardBreak", "horizontalRule"} and children:
            raise HTTPException(422, "此类型不支持子内容")
        if kind in {"bulletList", "orderedList", "taskList"}:
            allowed = "taskItem" if kind == "taskList" else "listItem"
            if not children or any(c["type"] != allowed for c in children):
                raise HTTPException(422, "列表结构无效")
        if kind in {"doc", "blockquote", "listItem", "taskItem"} and any(c["type"] in inline | {"doc", "listItem", "taskItem"} for c in children):
            raise HTTPException(422, "内容块层级无效")
        if kind in {"listItem", "taskItem"} and (not children or children[0]["type"] != "paragraph"):
            raise HTTPException(422, "列表项必须以段落开始")
        if kind == "blockquote" and not children:
            raise HTTPException(422, "引用块不能为空")
        return out

    result = node(body)
    if result["type"] != "doc":
        raise HTTPException(422, "笔记必须使用 doc 根节点")
    if not result.get("content"):
        return empty_body()
    return result


def block_text(node):
    if node.get("type") == "text":
        return node.get("text", "")
    if node.get("type") == "hardBreak":
        return "\n"
    return "".join(block_text(child) for child in node.get("content", []))


def text_blocks(body):
    """Index leaf text blocks once, retaining a stable editor anchor."""
    result = []
    def visit(node):
        if node.get("type") in {"paragraph", "heading", "codeBlock"}:
            text = block_text(node).strip()
            if text:
                result.append((node["attrs"]["blockId"], text))
        else:
            for child in node.get("content", []):
                visit(child)
    visit(body)
    return result


def body_text(body):
    return "\n".join(text for _, text in text_blocks(body))
