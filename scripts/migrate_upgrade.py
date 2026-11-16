"""Back up rows, then apply repeatable additive schema migration (no model calls)."""
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main  # registers metadata, does not start app
from sqlalchemy import inspect, text
from config.database import async_engine
from services.upgrade_migration import migrate_upgrade
from services.memory_migration import migrate_memory

async def run():
    target=Path(__file__).resolve().parents[1]/'logs/backups'/('upgrade-migration-'+datetime.now().strftime('%Y%m%d-%H%M%S'))
    target.mkdir(parents=True,exist_ok=True)
    try:
        async with async_engine.begin() as db:
            for name in await db.run_sync(lambda c:inspect(c).get_table_names()):
                rows=(await db.execute(text('SELECT * FROM `'+name.replace('`','``')+'`'))).mappings().all()
                (target/(name+'.json')).write_text(json.dumps([dict(r) for r in rows],ensure_ascii=False,default=str),encoding='utf-8')
            await db.run_sync(migrate_memory)
            await db.run_sync(migrate_upgrade)
            await db.run_sync(migrate_upgrade)
        print('Migration verified twice; private row backup:',target)
    finally:await async_engine.dispose()

if __name__=='__main__':asyncio.run(run())
