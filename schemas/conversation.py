from pydantic import BaseModel, Field, field_validator


class ConversationCreate(BaseModel):
    title: str = Field(
        min_length=1,
        max_length=100
    )

    @field_validator("title")
    @classmethod
    def not_blank(cls, value):
        value = " ".join(value.split())
        if not value:
            raise ValueError("请输入会话名称")
        return value
