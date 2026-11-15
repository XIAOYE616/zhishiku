from typing import Literal
from pydantic import BaseModel, Field


class NoteCreate(BaseModel):
    title: str = Field(default="无标题", max_length=255)
    parent_id: str | None = None
    body_json: dict | None = None


class NoteSave(BaseModel):
    base_revision: int = Field(ge=1)
    title: str = Field(max_length=255)
    body_json: dict


class NoteMove(BaseModel):
    parent_id: str | None = None
    position: int = Field(default=0, ge=0)


class NoteMeta(BaseModel):
    is_favorite: bool


class NoteRestore(BaseModel):
    base_revision: int = Field(ge=1)
    revision: int = Field(ge=1)


class RetrievalScope(BaseModel):
    type: Literal["all", "files", "page", "subtree"] = "all"
    page_id: str | None = None
