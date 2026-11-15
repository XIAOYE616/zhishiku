from datetime import date
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession
from config.database import get_db
from dependencies.auth import get_current_user
from models.user import User
from services import plans

router = APIRouter(prefix="/api/plans", tags=["plans"])


class PlanCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    planned_date: date
    planned_time: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")

    @field_validator("title")
    @classmethod
    def clean_title(cls, value):
        value = " ".join(value.split())
        if not value:
            raise ValueError("请输入计划内容")
        return value


class PlanPatch(BaseModel):
    base_revision: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=160)
    planned_date: date | None = None
    planned_time: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    completed: bool | None = None

    @field_validator("title", "planned_date")
    @classmethod
    def not_null(cls, value):
        if value is None:
            raise ValueError("内容和日期不能为空")
        return PlanCreate.clean_title(value) if isinstance(value, str) else value


class PlanDelete(BaseModel):
    base_revision: int = Field(ge=1)


@router.get("")
async def overview(day: date | None = None, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await plans.overview(db, user.userid, day)


@router.post("", status_code=201)
async def create(data: PlanCreate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return plans.payload(await plans.create(db, user.userid, data))


@router.patch("/{task_id}")
async def change(task_id: str, data: PlanPatch, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return plans.payload(await plans.change(db, user.userid, task_id, data))


@router.delete("/{task_id}")
async def remove(task_id: str, data: PlanDelete, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await plans.change(db, user.userid, task_id, data, remove=True)
    return {"ok": True}
