"""User-owned plans; completion timestamps are stored as naive UTC."""
from datetime import date, datetime
from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Index
from sqlalchemy.orm import Mapped, mapped_column
from models.user import Base


class PlanTask(Base):
    __tablename__ = "plan_task"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("User.userid"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    planned_date: Mapped[date] = mapped_column(Date)
    planned_time: Mapped[str | None] = mapped_column(String(5), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (Index("ix_plan_owner_day", "user_id", "planned_date"), Index("ix_plan_owner_completed", "user_id", "completed_at"))
