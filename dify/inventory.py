import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config.database import AsyncSessionLocal, async_engine
from sqlalchemy import text

async_engine.echo = False


async def main():
    async with AsyncSessionLocal() as session:
        rows = await session.execute(text('SELECT u.userid, COUNT(DISTINCT d.id) AS documents, COUNT(c.id) AS chunks FROM `User` u LEFT JOIN knowledge_document d ON d.user_id=u.userid LEFT JOIN knowledge_chunk c ON c.document_id=d.id GROUP BY u.userid ORDER BY documents DESC'))
        print(json.dumps([dict(row) for row in rows.mappings()], ensure_ascii=False))
    await async_engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
