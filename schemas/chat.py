from pydantic import BaseModel
from typing import Literal


class Chat(BaseModel):
    conversation_id: int
    message: str
    mode: Literal["normal", "deep"] = "normal"
    use_web: bool = False
    use_graph: bool = False

