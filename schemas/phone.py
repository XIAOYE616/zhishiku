import os
from typing import Literal

from pydantic import BaseModel, Field, model_validator

ActionType = Literal["tap", "swipe", "type", "key", "wait"]


def _default_max_actions() -> int:
    try:
        return max(1, min(40, int(os.getenv("PHONE_MAX_ACTIONS", "15"))))
    except ValueError:
        return 15


class TaskCreate(BaseModel):
    goal: str = Field(min_length=1, max_length=500)
    controller: Literal["auto", "adb", "hid"] = "auto"
    max_actions: int = Field(default_factory=_default_max_actions, ge=1, le=40)


class ManualAction(BaseModel):
    type: ActionType
    x: int | None = Field(default=None, ge=0, le=1000)
    y: int | None = Field(default=None, ge=0, le=1000)
    x2: int | None = Field(default=None, ge=0, le=1000)
    y2: int | None = Field(default=None, ge=0, le=1000)
    duration_ms: int = Field(default=300, ge=50, le=3000)
    text: str | None = Field(default=None, max_length=2000)
    key: str | None = Field(default=None, max_length=20)
    ms: int = Field(default=500, ge=50, le=5000)

    @model_validator(mode="after")
    def check_shape(self):
        if self.type in ("tap", "swipe") and (self.x is None or self.y is None):
            raise ValueError("点击/滑动需要 x、y 坐标")
        if self.type == "swipe" and (self.x2 is None or self.y2 is None):
            raise ValueError("滑动需要 x2、y2 坐标")
        if self.type == "type" and not self.text:
            raise ValueError("输入动作需要 text")
        if self.type == "key" and not self.key:
            raise ValueError("按键动作需要 key")
        return self
