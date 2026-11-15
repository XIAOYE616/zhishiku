"""关键词检索:优先用 MySQL FULLTEXT(ngram),拿不到索引时退回 LIKE。

旧实现是 ``content LIKE %词%`` 加 ``ORDER BY created_at DESC``:
既扫全表,又按上传时间排序 —— 命中的是"最近上传的",不是"最相关的"。
换成 ngram 全文索引后,既走索引,又能按相关度排序。
"""
from __future__ import annotations

import logging
import re

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

# None = 还没试过;True = 可用;False = 这台库不支持,以后都走 LIKE
_fts_supported: bool | None = None
_BOOLEAN_NOISE = re.compile(r'[+\-><()~*"@]')

_FTS_SQL = text(
    """
    SELECT
        c.id            AS chunk_id,
        c.document_id   AS document_id,
        d.filename      AS filename,
        c.content       AS content,
        c.heading_path  AS heading_path,
        c.page_no       AS page_no,
        MATCH(c.content) AGAINST (:q IN BOOLEAN MODE) AS score
    FROM knowledge_chunk c
    JOIN knowledge_document d ON d.id = c.document_id
    WHERE d.user_id = :user_id
      AND MATCH(c.content) AGAINST (:q IN BOOLEAN MODE)
    ORDER BY score DESC
    LIMIT :limit
    """
)

_LIKE_SQL = text(
    """
    SELECT
        c.id            AS chunk_id,
        c.document_id   AS document_id,
        d.filename      AS filename,
        c.content       AS content,
        c.heading_path  AS heading_path,
        c.page_no       AS page_no
    FROM knowledge_chunk c
    JOIN knowledge_document d ON d.id = c.document_id
    WHERE d.user_id = :user_id
      AND c.content LIKE :pattern
    ORDER BY c.created_at DESC
    LIMIT :limit
    """
)


def _boolean_query(keyword: str) -> str:
    """把用户关键词变成 BOOLEAN MODE 查询,顺手去掉运算符避免语法错误。"""
    cleaned = _BOOLEAN_NOISE.sub(" ", keyword or "").strip()
    if not cleaned:
        return ""
    tokens = [token for token in cleaned.split() if token]
    return " ".join(f"+{token}" for token in tokens)


def _dialect_supports_fulltext(db: AsyncSession) -> bool:
    """只有 MySQL/MariaDB 有这套 MATCH…AGAINST 语法,别的库直接走 LIKE。"""
    bind = getattr(db, "bind", None)
    name = getattr(getattr(bind, "dialect", None), "name", "") or ""
    return name in {"mysql", "mariadb"}


async def search_chunks_by_keyword(
    db: AsyncSession,
    user_id: int,
    keyword: str,
    limit: int = 10,
):
    global _fts_supported

    if _fts_supported is not False and _dialect_supports_fulltext(db):
        query = _boolean_query(keyword)
        if query:
            try:
                result = await db.execute(
                    _FTS_SQL,
                    {"q": query, "user_id": user_id, "limit": limit},
                )
                _fts_supported = True
                return [
                    {
                        "document_id": row.document_id,
                        "chunk_id": row.chunk_id,
                        "filename": row.filename,
                        "content": row.content,
                        "heading_path": row.heading_path,
                        "page_no": row.page_no,
                        "keyword_score": float(row.score or 0.0),
                        "matched_by": ["keyword"],
                        "source_type": "file",
                    }
                    for row in result.all()
                ]
            except Exception as error:  # noqa: BLE001 - 检索降级优先
                code = getattr(getattr(error, "orig", None), "args", [None])[0]
                if code in (1191, 1064, 1054):
                    if _fts_supported is None:
                        logger.warning(
                            "全文索引不可用,已退回 LIKE 关键词检索(建议运行 "
                            "scripts/knowledge_index.py 建索引): %s",
                            error,
                        )
                    _fts_supported = False
                else:
                    logger.warning("关键词全文检索失败,本次退回 LIKE: %s", error)

    return await _like_search(db, user_id, keyword, limit)


async def _like_search(db: AsyncSession, user_id: int, keyword: str, limit: int):
    pattern = "%" + keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    result = await db.execute(
        _LIKE_SQL,
        {"user_id": user_id, "pattern": pattern, "limit": limit},
    )
    return [
        {
            "document_id": row.document_id,
            "chunk_id": row.chunk_id,
            "filename": row.filename,
            "content": row.content,
            "heading_path": row.heading_path,
            "page_no": row.page_no,
            "matched_by": ["keyword"],
            "source_type": "file",
        }
        for row in result.all()
    ]


def fts_status() -> str:
    """给健康检查和测试用:supported / unsupported / unknown。"""
    if _fts_supported is None:
        return "unknown"
    return "supported" if _fts_supported else "unsupported"


def reset_fts_state() -> None:
    """测试里切换数据库后重置探测结果。"""
    global _fts_supported
    _fts_supported = None
