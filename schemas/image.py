from pydantic import BaseModel, Field, field_validator


class ImageGenerateRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=800)

    @field_validator("prompt")
    @classmethod
    def not_blank(cls, value):
        if not value.strip():
            raise ValueError("请输入图片描述")
        return value.strip()
