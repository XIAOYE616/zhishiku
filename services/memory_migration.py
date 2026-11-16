"""Additive, repeatable migration for optional enhanced memory."""
from sqlalchemy import inspect, text
from models.user_memory import UserMemory, UserMemoryIndex


def migrate_memory(connection):
    UserMemory.__table__.create(connection, checkfirst=True)
    inspector = inspect(connection)
    if "protected" not in {c["name"] for c in inspector.get_columns("user_memory")}:
        connection.execute(text("ALTER TABLE user_memory ADD COLUMN protected BOOLEAN NOT NULL DEFAULT 0"))
    inspector.clear_cache()
    existing={c['name'] for c in inspector.get_columns('user_memory')}
    for name,ddl in {'active':'BOOLEAN NOT NULL DEFAULT 1','supersedes_id':'INTEGER NULL','memory_key':'VARCHAR(100) NULL'}.items():
        if name not in existing:connection.execute(text(f'ALTER TABLE user_memory ADD COLUMN {name} {ddl}'))
    inspector.clear_cache()
    if "ix_memory_user_protected" not in {i["name"] for i in inspector.get_indexes("user_memory")}:
        connection.execute(text("CREATE INDEX ix_memory_user_protected ON user_memory (user_id, protected)"))
    UserMemoryIndex.__table__.create(connection, checkfirst=True)
