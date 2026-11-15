"""Idempotent additive migration, callable from startup and the explicit CLI."""
from sqlalchemy import inspect, text
from models.note import NotePage, NoteRevision, NoteChunk, NoteIndexState


def migrate_notes(connection):
    for model in (NotePage, NoteRevision, NoteChunk, NoteIndexState):
        model.__table__.create(connection, checkfirst=True)
    if connection.dialect.name == "mysql":
        column = next(c for c in inspect(connection).get_columns("note_page") if c["name"] == "body_text")
        if str(column["type"]).upper() != "LONGTEXT":
            connection.execute(text("ALTER TABLE note_page MODIFY COLUMN body_text LONGTEXT NOT NULL"))
    inspector = inspect(connection)
    if "message" in inspector.get_table_names():
        columns = {c["name"] for c in inspector.get_columns("message")}
        if "sources_json" not in columns:
            connection.execute(text("ALTER TABLE message ADD COLUMN sources_json JSON NULL"))
