import re


def split_text(
    text: str,
    chunk_size: int = 500,  # 每段最多多少字
    overlap: int = 80,# 相邻两段重复多少字  overlap 就是让相邻段落共享一段文字，防止重要信息恰好落在切割点上
) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()

    if not text:
        return []

    chunks = []
    start = 0

    while start < len(text):
        end = min(start + chunk_size, len(text))

        if end < len(text):
            positions = [
                text.rfind(mark, start, end)
                for mark in "。！？；"
            ]
            sentence_end = max(positions)

            if sentence_end > start + chunk_size // 2:
                end = sentence_end + 1

        chunk = text[start:end].strip()

        if chunk:
            chunks.append(chunk)

        if end >= len(text):
            break

        start = max(end - overlap, start + 1)

    return chunks