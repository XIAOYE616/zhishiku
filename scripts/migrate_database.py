"""Apply the same additive database migration as startup, without AI workers."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.database import async_engine
from main import create_tables


async def migrate():
    try:
        await create_tables()
        print("数据库增量迁移已完成；未启动模型、任务队列或硬件服务。")
    finally:
        await async_engine.dispose()


if __name__ == "__main__":
    asyncio.run(migrate())
