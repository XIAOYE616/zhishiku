from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select, update
from models.plan_task import PlanTask

CHINA = timezone(timedelta(hours=8))


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def today(now=None):
    return (now or utc_now()).replace(tzinfo=timezone.utc).astimezone(CHINA).date()


def payload(task):
    completed = task.completed_at.replace(tzinfo=timezone.utc).astimezone(CHINA).isoformat() if task.completed_at else None
    return dict(id=task.id, title=task.title, planned_date=task.planned_date.isoformat(), planned_time=task.planned_time,
                completed_at=completed, revision=task.revision)


async def owned(db, user_id, task_id):
    task = await db.scalar(select(PlanTask).where(PlanTask.id == task_id, PlanTask.user_id == user_id, PlanTask.deleted_at.is_(None)))
    if task is None:
        raise HTTPException(404, "计划不存在")
    return task


async def create(db, user_id, data):
    task = PlanTask(id=str(uuid4()), user_id=user_id, title=data.title, planned_date=data.planned_date,
                    planned_time=data.planned_time, created_at=utc_now(), revision=1)
    db.add(task)
    await db.commit()
    return task


async def change(db, user_id, task_id, data, *, remove=False):
    task = await owned(db, user_id, task_id)
    if task.revision != data.base_revision:
        raise HTTPException(409, "计划已在其他窗口更新，请刷新后重试")
    values = {"revision": task.revision + 1}
    if remove:
        values["deleted_at"] = utc_now()
    else:
        for key in ("title", "planned_date", "planned_time"):
            if key in data.model_fields_set:
                values[key] = getattr(data, key)
        if data.completed is not None:
            values["completed_at"] = (task.completed_at or utc_now()) if data.completed else None
    result = await db.execute(update(PlanTask).where(PlanTask.id == task_id, PlanTask.user_id == user_id,
                             PlanTask.revision == data.base_revision, PlanTask.deleted_at.is_(None)).values(**values))
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(409, "计划已更新，请刷新后重试")
    await db.commit()
    await db.refresh(task)
    return task


async def overview(db, user_id, day: date | None = None, *, now=None):
    current_day = today(now)
    chosen = day or current_day
    yesterday = current_day - timedelta(days=1)
    start = datetime.combine(yesterday, time(), tzinfo=CHINA).astimezone(timezone.utc).replace(tzinfo=None)
    end = start + timedelta(days=1)
    base = select(PlanTask).where(PlanTask.user_id == user_id, PlanTask.deleted_at.is_(None))
    scheduled = list((await db.scalars(base.where(PlanTask.planned_date == chosen).order_by(PlanTask.created_at))).all())
    scheduled.sort(key=lambda t: (bool(t.completed_at), t.planned_time or "99:99", t.created_at))
    done = list((await db.scalars(base.where(PlanTask.completed_at >= start, PlanTask.completed_at < end)
                                 .order_by(PlanTask.completed_at))).all())
    return dict(today=current_day.isoformat(), day=chosen.isoformat(), yesterday=yesterday.isoformat(),
                timezone="Asia/Shanghai", tasks=[payload(t) for t in scheduled], yesterday_completed=[payload(t) for t in done])


def device_text(data):
    lines = ["今日计划 " + data["today"], ""]
    for group, header in ((data["tasks"], None), (data["yesterday_completed"], "昨日完成 " + data["yesterday"])):
        if header:
            lines.extend(["", header, ""])
        if not group:
            lines.append("暂无记录")
        for item in group[:8]:
            title = " ".join(item["title"].split())[:40]
            prefix = "[完成] " if item["completed_at"] else "[待办] "
            lines.append(prefix + ((item["planned_time"] + " ") if item["planned_time"] else "") + title)
        if len(group) > 8:
            lines.append("其余 %d 项请在网页查看" % (len(group) - 8))
    return "\n".join(lines)


def device_items(data):
    def compact(item):
        return dict(id=item["id"], title=" ".join(item["title"].split())[:40], planned_time=item["planned_time"],
                    completed=bool(item["completed_at"]), revision=item["revision"])
    return dict(today=data["today"], yesterday=data["yesterday"],
                tasks=[compact(t) for t in data["tasks"][:8]],
                yesterday_completed=[compact(t) for t in data["yesterday_completed"][:8]],
                today_total=len(data["tasks"]), yesterday_total=len(data["yesterday_completed"]))
