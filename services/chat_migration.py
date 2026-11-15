"""Idempotent additive migration shared by the web and device services."""
from sqlalchemy import inspect, text


def migrate_chat(connection):
    inspector=inspect(connection)
    if 'conversation' not in inspector.get_table_names():return
    columns={c['name'] for c in inspector.get_columns('conversation')}
    if 'updated_at' not in columns:
        connection.execute(text('ALTER TABLE conversation ADD COLUMN updated_at DATETIME NULL'))
    connection.execute(text('''UPDATE conversation c LEFT JOIN
        (SELECT conversation_id,MAX(created_at) latest FROM message GROUP BY conversation_id) m
        ON m.conversation_id=c.id SET c.updated_at=COALESCE(m.latest,c.created_at)
        WHERE c.updated_at IS NULL'''))
