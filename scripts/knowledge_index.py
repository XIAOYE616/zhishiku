"""建/查/删知识块全文索引。

用法(在项目根目录,用装了依赖的虚拟环境)::

    .\\.venv311\\Scripts\\python.exe scripts\\knowledge_index.py --check
    .\\.venv311\\Scripts\\python.exe scripts\\knowledge_index.py --create

中文检索依赖 MySQL 的 ngram 分词器(``ngram_token_size`` 通常为 2)。
拿不到 ngram 时脚本只报告、不改表;检索层会自动退回 LIKE。
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import text  # noqa: E402

from config.database import async_engine  # noqa: E402

INDEX_NAME = "ft_knowledge_chunk_content"
TABLE = "knowledge_chunk"


async def ngram_token_size(conn) -> int | None:
    result = await conn.execute(text("SHOW VARIABLES LIKE 'ngram_token_size'"))
    row = result.first()
    if row is None:
        return None
    try:
        return int(row[1])
    except (TypeError, ValueError):
        return None


async def index_exists(conn) -> bool:
    result = await conn.execute(
        text(
            "SELECT COUNT(*) FROM information_schema.statistics "
            "WHERE table_schema = DATABASE() AND table_name = :table "
            "AND index_name = :index"
        ),
        {"table": TABLE, "index": INDEX_NAME},
    )
    return bool(result.scalar())


async def chunk_count(conn) -> int:
    result = await conn.execute(text(f"SELECT COUNT(*) FROM `{TABLE}`"))
    return int(result.scalar() or 0)


async def check(conn) -> int:
    size = await ngram_token_size(conn)
    exists = await index_exists(conn)
    total = await chunk_count(conn)
    print(f"表 {TABLE}: {total} 条文本块")
    print(f"ngram_token_size: {size if size is not None else '不可用(未启用 ngram 分词器)'}")
    print(f"全文索引 {INDEX_NAME}: {'已存在' if exists else '不存在'}")
    if not exists and size is None:
        print("提示:当前库不支持 ngram,建索引也不会改善中文检索;检索会自动走 LIKE。")
    return 0 if (exists or size is not None) else 1


async def create(conn) -> int:
    if await index_exists(conn):
        print(f"索引 {INDEX_NAME} 已存在,跳过。")
        return 0
    size = await ngram_token_size(conn)
    if size is None:
        print("当前库不支持 ngram 分词器,未创建全文索引;检索会继续使用 LIKE。")
        return 1
    total = await chunk_count(conn)
    print(f"开始为 {total} 条文本块建全文索引(大表可能需要几分钟)…")
    await conn.execute(
        text(
            f"ALTER TABLE `{TABLE}` ADD FULLTEXT INDEX `{INDEX_NAME}` (`content`) "
            "WITH PARSER ngram"
        )
    )
    print("完成。")
    return 0


async def drop(conn) -> int:
    if not await index_exists(conn):
        print("索引不存在,无需删除。")
        return 0
    await conn.execute(text(f"ALTER TABLE `{TABLE}` DROP INDEX `{INDEX_NAME}`"))
    print("已删除全文索引。")
    return 0


async def main() -> int:
    parser = argparse.ArgumentParser(description="知识块全文索引维护")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="检查环境与索引状态")
    group.add_argument("--create", action="store_true", help="创建 ngram 全文索引")
    group.add_argument("--drop", action="store_true", help="删除全文索引")
    args = parser.parse_args()

    async with async_engine.begin() as conn:
        if args.create:
            return await create(conn)
        if args.drop:
            return await drop(conn)
        return await check(conn)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
