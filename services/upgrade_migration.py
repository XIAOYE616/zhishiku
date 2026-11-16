from sqlalchemy import inspect, text
from models.knowledge_task import KnowledgeTask
from models.document_job import DocumentJob


def migrate_upgrade(connection):
    inspector = inspect(connection)
    additions = {
      'User': {'rag_revision':'BIGINT NOT NULL DEFAULT 0'},
      'knowledge_task': {'lease_token':'VARCHAR(64) NULL','heartbeat_at':'DATETIME NULL','dispatched_at':'DATETIME NULL','attempts':'INTEGER NOT NULL DEFAULT 0','checkpoint_json':'TEXT NULL'},
      'user_memory': {'active':'BOOLEAN NOT NULL DEFAULT 1','supersedes_id':'INTEGER NULL','memory_key':'VARCHAR(100) NULL'},
    }
    for table, columns in additions.items():
        # Windows MySQL can fold `User` to `user`; migrate the physical name.
        table={name.casefold():name for name in inspector.get_table_names()}.get(table.casefold())
        if table is None: continue
        existing = {c['name'] for c in inspector.get_columns(table)}
        for name, ddl in columns.items():
            if name not in existing:
                connection.execute(text(f'ALTER TABLE `{table}` ADD COLUMN `{name}` {ddl}'))
        inspector.clear_cache()
    DocumentJob.__table__.create(connection, checkfirst=True)
