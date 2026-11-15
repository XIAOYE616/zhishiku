"""Task orchestration for the phone workbench: one phone, one running task."""
import asyncio
import logging
from contextlib import suppress
from datetime import datetime
from uuid import uuid4

from sqlalchemy import select

from config.database import AsyncSessionLocal
from models.phone_task import PhoneTask
from services import phone_adb, phone_link
from services.phone_agent import (
    AdbController,
    HidController,
    PhoneAgent,
    PhoneAgentError,
    PhoneInputError,
    make_ask,
)

logger = logging.getLogger("uvicorn.error")

TERMINAL = {"completed", "failed", "stopped"}


class TaskBusy(RuntimeError):
    pass


def public_task(task: PhoneTask) -> dict:
    return {
        "id": task.id,
        "goal": task.goal,
        "status": task.status,
        "controller": task.controller,
        "max_actions": task.max_actions,
        "steps": task.steps or [],
        "step_count": len(task.steps or []),
        "summary": task.summary,
        "error": task.error,
        "created_at": task.created_at.isoformat(timespec="seconds") if task.created_at else None,
        "updated_at": task.updated_at.isoformat(timespec="seconds") if task.updated_at else None,
    }


class TaskRegistry:
    def __init__(self):
        self._running: dict[str, asyncio.Task] = {}
        self._agents: dict[str, PhoneAgent] = {}
        self._subscribers: dict[str, set[asyncio.Queue]] = {}
        self._lock = asyncio.Lock()

    def active(self) -> dict | None:
        for task_id, task in self._running.items():
            if not task.done():
                agent = self._agents.get(task_id)
                return {"id": task_id, "stopped": bool(agent and agent.stopped)}
        return None

    async def start(self, db, user_id: int, goal: str, controller: str, max_actions: int) -> PhoneTask:
        async with self._lock:
            if self.active() is not None:
                raise TaskBusy("已有手机任务在运行，请先停止")
            serial, width, height, mode = await self._prepare(controller)
            task = PhoneTask(
                id=str(uuid4()),
                user_id=user_id,
                goal=goal,
                status="queued",
                controller=mode,
                max_actions=max_actions,
                steps=[],
            )
            db.add(task)
            await db.commit()
            await db.refresh(task)
            self._running[task.id] = asyncio.create_task(self._run(task.id, goal, serial, width, height, mode, max_actions))
            return task

    async def _prepare(self, requested: str) -> tuple[str | None, int, int, str]:
        connected = phone_link.link.connected
        mode = requested
        if mode == "auto":
            mode = "hid" if connected else "adb"
        if mode == "hid" and not connected:
            raise PhoneAgentError("ESP32-S3 未连接，无法使用 HID 控制器")
        devices = await phone_adb.devices()
        ready = [item for item in devices if item["state"] == "device"]
        if not ready:
            raise PhoneAgentError("没有已授权的手机，请连接 USB 或无线调试后重试")
        serial = ready[0]["serial"]
        width, height = await phone_adb.screen_size(serial)
        return serial, width, height, mode

    async def _run(self, task_id: str, goal: str, serial: str | None, width: int, height: int, mode: str, max_actions: int) -> None:
        controller = HidController(phone_link.link) if mode == "hid" else AdbController(serial, width, height)

        async def capture() -> bytes:
            return await phone_adb.screenshot(serial)

        try:
            agent = PhoneAgent(capture, make_ask(), controller, max_actions=max_actions)
            self._agents[task_id] = agent
            await self._update(task_id, status="running")
            self._publish(task_id, {"event": "status", "data": {"status": "running"}})
            result = await agent.run(goal, on_step=lambda step: self._record_step(task_id, step))
            await self._update(
                task_id,
                status=result.status,
                summary=result.summary,
                error=result.error,
                steps=result.steps,
            )
            self._publish(task_id, {"event": "status", "data": {"status": result.status, "summary": result.summary, "error": result.error}})
        except asyncio.CancelledError:
            await self._update(task_id, status="stopped", error="已停止")
            self._publish(task_id, {"event": "status", "data": {"status": "stopped"}})
            raise
        except (PhoneAgentError, PhoneInputError, phone_adb.AdbError, phone_link.PhoneLinkError) as error:
            await self._update(task_id, status="failed", error=str(error)[:500])
            self._publish(task_id, {"event": "status", "data": {"status": "failed", "error": str(error)}})
        except Exception:
            logger.exception("phone task failed task=%s", task_id)
            await self._update(task_id, status="failed", error="手机任务异常，请查看电脑日志")
            self._publish(task_id, {"event": "status", "data": {"status": "failed"}})
        finally:
            self._agents.pop(task_id, None)
            self._running.pop(task_id, None)
            self._close_subscribers(task_id)

    async def _record_step(self, task_id: str, step: dict) -> None:
        async with AsyncSessionLocal() as db:
            task = await db.get(PhoneTask, task_id)
            if task is None:
                return
            task.steps = [*(task.steps or []), step][:100]
            task.updated_at = datetime.now()
            await db.commit()
        self._publish(task_id, {"event": "step", "data": step})

    async def _update(self, task_id: str, **fields) -> None:
        async with AsyncSessionLocal() as db:
            task = await db.get(PhoneTask, task_id)
            if task is None:
                return
            for name, value in fields.items():
                setattr(task, name, value)
            task.updated_at = datetime.now()
            await db.commit()

    async def stop(self, db, user_id: int, task_id: str) -> dict:
        task = await db.scalar(select(PhoneTask).where(PhoneTask.id == task_id, PhoneTask.user_id == user_id))
        if task is None:
            raise LookupError("任务不存在")
        agent = self._agents.get(task_id)
        if agent is not None:
            agent.stop()
        running = self._running.get(task_id)
        if running is not None and not running.done():
            running.cancel()
            with suppress(asyncio.CancelledError):
                await running
        await db.refresh(task)
        if task.status not in TERMINAL:
            task.status = "stopped"
            task.updated_at = datetime.now()
            await db.commit()
        return public_task(task)

    async def get(self, db, user_id: int, task_id: str) -> PhoneTask | None:
        return await db.scalar(select(PhoneTask).where(PhoneTask.id == task_id, PhoneTask.user_id == user_id))

    async def recent(self, db, user_id: int, limit: int = 20) -> list[PhoneTask]:
        rows = await db.scalars(
            select(PhoneTask).where(PhoneTask.user_id == user_id).order_by(PhoneTask.created_at.desc()).limit(limit)
        )
        return list(rows)

    def subscribe(self, task_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        self._subscribers.setdefault(task_id, set()).add(queue)
        return queue

    def unsubscribe(self, task_id: str, queue: asyncio.Queue) -> None:
        queues = self._subscribers.get(task_id)
        if queues is not None:
            queues.discard(queue)
            if not queues:
                self._subscribers.pop(task_id, None)

    def _publish(self, task_id: str, payload: dict) -> None:
        for queue in self._subscribers.get(task_id, set()):
            queue.put_nowait(payload)

    def _close_subscribers(self, task_id: str) -> None:
        for queue in self._subscribers.pop(task_id, set()):
            queue.put_nowait(None)


registry = TaskRegistry()
