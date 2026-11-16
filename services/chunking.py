"""Token-safe structural chunks with exact offsets into canonical parsed text."""
from dataclasses import dataclass
from services.document_structure import HEADING, TURN
from services.embedding_tokens import context_prefix, text_spans, token_count

TARGET_CHARS, MAX_CHARS, OVERLAP_CHARS = 380, 520, 60
ROLE_LABELS = {"user":"用户", "assistant":"AI", "system":"系统", "tool":"工具"}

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

def block_text(block):
    body = block.text.strip()
    return f"{ROLE_LABELS.get(block.role, block.role or '对话')}:{body}" if block.kind == TURN else body

def canonical_text(blocks):
    return "\n".join(block_text(block) for block in blocks)

def chunk_blocks(blocks, doc_title="", target=TARGET_CHARS, max_chars=MAX_CHARS, overlap=OVERLAP_CHARS):
    if target <= 0 or max_chars <= 0 or overlap < 0:
        raise ValueError("Invalid chunk sizes")
    if not blocks:
        return []
    source = canonical_text(blocks)
    chunks, stack = [], []
    cursor = 0
    buffered = None
    def emit(start, end, page, path):
        prefix = context_prefix(doc_title, path)
        for a, b in text_spans(source[start:end], prefix, max_chars, overlap):
            body = source[start+a:start+b]
            chunks.append(Chunk(body, prefix+body, path, page, start+a, start+b, len(chunks), token_count(body)))
    for block in blocks:
        body = block_text(block)
        start, end = cursor, cursor + len(body)
        cursor = end + 1
        if block.kind == HEADING:
            if buffered: emit(*buffered); buffered=None
            level = block.level or 1
            while stack and stack[-1][0] >= level: stack.pop()
            stack.append((level, body))
            continue
        if not body:
            continue
        path = " › ".join(label for _, label in stack)
        if buffered:
            old_start, old_end, page, old_path = buffered
            if page == block.page_no and old_path == path and end-old_start <= target:
                buffered = (old_start, end, page, path)
                continue
            emit(*buffered)
            same_section = page == block.page_no and old_path == path
            seed = min(overlap, old_end-old_start) if same_section else 0
            if seed and end-(old_end-seed) <= max_chars:
                start = old_end-seed
        buffered=(start,end,block.page_no,path)
        if end-start >= max_chars:
            emit(*buffered);buffered=None
    if buffered: emit(*buffered)
    # A short plain-text note may be classified entirely as headings.
    # Keep that content searchable instead of treating the file as empty.
    if not chunks and source.strip():
        offset=0
        for block in blocks:
            body=block_text(block)
            if body:emit(offset,offset+len(body),block.page_no,'')
            offset+=len(body)+1
    return chunks
