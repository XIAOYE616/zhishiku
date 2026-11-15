"""Only add the new plans table; never modify existing tables or user records."""
import asyncio
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config.database import async_engine
from models.plan_task import PlanTask


async def main():
    async with async_engine.begin() as conn:
        await conn.run_sync(lambda sync: PlanTask.__table__.create(sync, checkfirst=True))
    await async_engine.dispose()
    print("Plans table ready")


if __name__ == "__main__":
    asyncio.run(main())
