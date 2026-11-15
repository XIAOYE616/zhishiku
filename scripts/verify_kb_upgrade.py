"""一次性体检:确认知识库升级所需的库结构、索引和数据是否就位。

用法(项目根目录):

    .\\.venv311\\Scripts\\python.exe scripts\\verify_kb_upgrade.py

不需要启动 Web 服务;连不上数据库时只报告,不抛异常。
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import text  # noqa: E402

from config.database import async_engine  # noqa: E402

OK = "  [ok]  "
WARN = "  [warn]"
TODO = "  [todo]"


async def column_exists(conn, table: str, column: str) -> bool:
    result = await conn.execute(
        text(
            "SELECT COUNT(*) FROM information_schema.columns "
            "WHERE table_schema = DATABASE() AND table_name = :t AND column_name = :c"
        ),
        {"t": table, "c": column},
    )
    return bool(result.scalar())


async def table_exists(conn, table: str) -> bool:
    result = await conn.execute(
        text(
            "SELECT COUNT(*) FROM information_schema.tables "
            "WHERE table_schema = DATABASE() AND table_name = :t"
        ),
        {"t": table},
    )
    return bool(result.scalar())


async def count(conn, sql: str, **params) -> int:
    result = await conn.execute(text(sql), params)
    return int(result.scalar() or 0)


async def main() -> int:
    problems = 0
    async with async_engine.connect() as conn:
        version = (await conn.execute(text("SELECT VERSION()"))).scalar()
        database = (await conn.execute(text("SELECT DATABASE()"))).scalar()
        print(f"数据库:{database} (MySQL {version})\n")

        # 1. ngram 全文索引
        ngram_row = (await conn.execute(text("SHOW VARIABLES LIKE 'ngram_token_size'"))).first()
        if ngram_row is None:
            print(f"{WARN} 没有 ngram 分词器,中文关键词检索会退回 LIKE(慢但能用)")
            problems += 1
        else:
            print(f"{OK} ngram_token_size = {ngram_row[1]}")

        index_count = await count(
            conn,
            "SELECT COUNT(*) FROM information_schema.statistics "
            "WHERE table_schema = DATABASE() AND table_name = 'knowledge_chunk' "
            "AND index_name = 'ft_knowledge_chunk_content'",
        )
        if index_count:
            print(f"{OK} 全文索引 ft_knowledge_chunk_content 已存在")
        else:
            print(f"{TODO} 全文索引未创建,运行:python scripts/knowledge_index.py --create")
            problems += 1

        # 2. 新增字段
        expected = {
            "knowledge_document": ["source_kind", "collection_id", "meta_json"],
            "knowledge_chunk": ["heading_path", "page_no", "token_count", "char_start", "char_end"],
            "knowledge_entity": ["normalized_name", "mention_count"],
        }
        for table, columns in expected.items():
            if not await table_exists(conn, table):
                print(f"{TODO} 表 {table} 不存在(服务启动时会自动创建)")
                problems += 1
                continue
            missing = [c for c in columns if not await column_exists(conn, table, c)]
            if missing:
                print(f"{TODO} {table} 缺少字段:{', '.join(missing)}(重启一次服务会自动补齐)")
                problems += 1
            else:
                print(f"{OK} {table} 字段齐全")

        for table in ("knowledge_collection", "knowledge_document_tag",
                      "knowledge_entity_alias", "knowledge_entity_document"):
            if await table_exists(conn, table):
                print(f"{OK} 表 {table} 已存在")
            else:
                print(f"{TODO} 表 {table} 不存在(重启一次服务会自动创建)")
                problems += 1

        # 3. 数据覆盖度
        total_chunks = await count(conn, "SELECT COUNT(*) FROM knowledge_chunk")
        if total_chunks:
            with_heading = await count(
                conn, "SELECT COUNT(*) FROM knowledge_chunk WHERE heading_path IS NOT NULL"
            )
            with_tokens = await count(
                conn, "SELECT COUNT(*) FROM knowledge_chunk WHERE token_count IS NOT NULL"
            )
            ratio = with_tokens / total_chunks
            print(
                f"{OK if ratio > 0.9 else TODO} 文本块 {total_chunks} 条,"
                f"有章节信息 {with_heading} 条,有 Token 估算 {with_tokens} 条({ratio:.0%})"
            )
            if ratio <= 0.9:
                print("         老资料需要重建:python scripts/reindex_knowledge.py --all")
                problems += 1
        else:
            print(f"{WARN} 还没有任何文本块,先上传资料")

        # 4. 图谱
        entities = await count(conn, "SELECT COUNT(*) FROM knowledge_entity")
        if entities:
            normalized = await count(
                conn, "SELECT COUNT(*) FROM knowledge_entity WHERE normalized_name IS NOT NULL"
            )
            relations = await count(conn, "SELECT COUNT(*) FROM knowledge_relation")
            links = await count(conn, "SELECT COUNT(*) FROM knowledge_entity_document")
            print(f"{OK} 实体 {entities} 个(已归一化 {normalized}),关系 {relations} 条,出处关联 {links} 条")
            if normalized < entities:
                print("         有实体还没归一化,重启服务会自动补齐(只补空值)")
            if links == 0 and relations > 0:
                print(f"{TODO} 实体还没有关联到资料块,重跑:python scripts/reindex_knowledge.py --all --graph")
                problems += 1
        else:
            print(f"{TODO} 图谱为空,运行:python scripts/reindex_knowledge.py --all --graph")
            problems += 1

    # 5. Redis
    try:
        from services.cache import get_cache_client

        client = get_cache_client()
        await client.ping()
        print(f"{OK} Redis 缓存可用")
        await client.aclose()
    except Exception as error:  # noqa: BLE001 - 体检脚本要跑完
        print(f"{WARN} Redis 不可用({error}),检索缓存会失效,但不影响正确性")

    print()
    if problems == 0:
        print("体检通过,可以打开 /graph.html 或手机端「图谱」查看。")
        return 0
    print(f"还有 {problems} 项待处理,按上面的 [todo] 逐条执行即可。")
    return 1


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except SystemExit:
        raise
    except Exception as error:  # noqa: BLE001
        print(f"连接数据库失败:{error}")
        print("请确认 MySQL 已启动,且 .env 里的 DATABASE_URL 正确。")
        raise SystemExit(2)
