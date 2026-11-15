"""Run with .venv311\\Scripts\\python.exe scripts\\migrate_notes.py."""
import asyncio
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config.database import async_engine
from services.note_migration import migrate_notes


async def main():
    async with async_engine.begin() as connection:
        await connection.run_sync(migrate_notes)
    await async_engine.dispose()
    print("笔记工作台迁移已完成（可重复执行）")


if __name__ == "__main__":
    asyncio.run(main())
