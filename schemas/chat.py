from pydantic import BaseModel, Field, model_validator
from typing import Literal
from schemas.note import RetrievalScope


class Chat(BaseModel):
    memory_enhanced: bool = False
    knowledge_mode: Literal["auto", "required", "off"] = "auto"
    scope: RetrievalScope | None = None
    conversation_id: int = Field(ge=1)
    message: str = Field(max_length=64000)
    mode: Literal["normal", "deep"] = "normal"
    use_web: bool = False
    use_graph: bool = False
    doc_mode: bool = False
    regenerate: bool = False

    @model_validator(mode="after")
    def require_message(self):
        if not self.regenerate and not self.message.strip():
            raise ValueError("请输入消息内容")
        return self


class RegenerateChat(BaseModel):
    memory_enhanced: bool = False
    knowledge_mode: Literal["auto", "required", "off"] = "auto"
    scope: RetrievalScope | None = None
    conversation_id: int = Field(ge=1)
    mode: Literal["normal", "deep"] = "normal"
    use_web: bool = False
    use_graph: bool = False
    doc_mode: bool = False
