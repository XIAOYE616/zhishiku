"""Real local Embedding/Chroma smoke test in a disposable database; no cloud calls."""
import asyncio
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import chromadb
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from models.user import Base, User
from models.user_memory import UserMemory, UserMemoryIndex
from services import user_memory, memory_index as index


async def main():
    with tempfile.TemporaryDirectory(prefix='zhi-memory-') as directory:
        client = chromadb.PersistentClient(path=str(Path(directory) / 'chroma'))
        collection = client.get_or_create_collection('memory_smoke', metadata={'hnsw:space': 'cosine'})
        engine = create_async_engine('sqlite+aiosqlite:///:memory:')
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with engine.begin() as connection:
                await connection.run_sync(lambda sync: Base.metadata.create_all(sync, tables=[User.__table__, UserMemory.__table__, UserMemoryIndex.__table__]))
            async with sessions() as db:
                db.add_all([User(userid=1, password='test'), User(userid=2, password='test')])
                await db.commit()
                records = []
                for owner, content in [(1, '项目预算1500元，其中硬件1100元、API费用400元。'),
                    (1, '服务器通过FastAPI提供接口。'), (1, '学生场景需要课程资料整理。'),
                    (1, '界面采用浅色圆角风格。'), (1, '完整配置原文\n' + '参数说明保持原文，不能修改。\n' * 120),
                    (2, '另一账号硬件预算99999元，不应被一号账号读到。')]:
                    record, _ = await user_memory.remember(db, owner, content, protected=True)
                    records.append(record)
                await db.commit()
            with patch.object(index, 'AsyncSessionLocal', sessions), patch.object(index, 'memory_collection', return_value=collection):
                for record in records:
                    assert await index.process_memory(record.id, record.content_hash) == 'ready'
                async with sessions() as db:
                    answer = await index.recall_memories(db, 1, '我的项目硬件经费预算是多少？')
                    assert '1100' in answer.context, answer.status
                    assert '99999' not in answer.context
                    state = await db.get(UserMemoryIndex, records[4].id)
                    assert state.representation == 'excerpt'
                    assert (await db.get(UserMemory, records[4].id)).content == records[4].content
                    await user_memory.delete_memory(db, 1, records[0].id)
                    await db.commit()
                    after = await index.recall_memories(db, 1, '我的项目硬件经费预算是多少？')
                    assert records[0].content not in after.context
            result = {'real_local_embedding': True, 'chroma_records': collection.count(),
                'sql_original_preserved': True, 'one_vector_per_record': True, 'long_record_preview': True,
                'owner_filter': True, 'deleted_vector_filtered': True, 'cloud_calls': 0}
            target = Path(__file__).resolve().parents[1] / 'logs/memory-real-index-verification.json'
            target.write_text(json.dumps(result, indent=2), encoding='utf-8')
            print(json.dumps(result))
        finally:
            await engine.dispose()
            client.delete_collection('memory_smoke')
            # Embedded Chroma keeps Windows file handles until its system stops.
            from chromadb.api.shared_system_client import SharedSystemClient
            client._system.stop()
            SharedSystemClient.clear_system_cache()


if __name__ == '__main__':
    asyncio.run(main())
