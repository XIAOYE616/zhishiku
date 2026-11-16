"""Back up existing memory rows before applying the additive migration."""
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import inspect, text
from config.database import async_engine
from services.memory_migration import migrate_memory


async def main():
    target = Path(__file__).resolve().parents[1] / "logs/backups" / ("memory-db-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    target.mkdir(parents=True, exist_ok=True)
    try:
        async with async_engine.begin() as connection:
            tables = await connection.run_sync(lambda sync: set(inspect(sync).get_table_names()))
            backup = {}
            for table in ("user_memory", "user_memory_index"):
                if table in tables:
                    backup[table] = [dict(row) for row in (await connection.execute(text(f"SELECT * FROM {table}"))).mappings()]
            (target / "memory-rows.json").write_text(json.dumps(backup, ensure_ascii=False, default=str, indent=2), encoding="utf-8")
            await connection.run_sync(migrate_memory)
        print("Memory migration completed; private backup:", target)
    finally:
        await async_engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
