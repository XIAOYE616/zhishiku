"""Phone workbench API: device status, tasks, live screenshots and manual input."""
import asyncio
import json
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from config.database import AsyncSessionLocal, get_db
from dependencies.auth import get_current_user
from models.user import User
from schemas.phone import ManualAction, TaskCreate
from services import phone_adb, phone_link
from services.phone_agent import (
    AdbController,
    HidController,
    PhoneAgentError,
    PhoneInputError,
    encode_jpeg,
    vision_config,
)
from services.phone_tasks import TaskBusy, public_task, registry, TERMINAL

logger = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api/phone", tags=["phone"])


@router.get("/status")
async def status(user: User = Depends(get_current_user)):
    adb_state = {"available": True, "devices": [], "error": None}
    try:
        adb_state["devices"] = await phone_adb.devices()
    except phone_adb.AdbError as error:
        adb_state.update(available=False, error=str(error))
    vision = vision_config()
    vision.pop("api_key", None)
    return {
        "data": {
            "adb": adb_state,
            "link": phone_link.link.status(),
            "vision": vision,
            "active": registry.active(),
        }
    }


@router.post("/tasks", status_code=202)
async def create_task(data: TaskCreate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        task = await registry.start(db, user.userid, data.goal.strip(), data.controller, data.max_actions)
    except TaskBusy as error:
        raise HTTPException(409, str(error)) from error
    except (PhoneAgentError, phone_adb.AdbError, phone_link.PhoneLinkError) as error:
        raise HTTPException(503, str(error)) from error
    return {"data": public_task(task)}


@router.get("/tasks")
async def list_tasks(limit: int = Query(default=20, ge=1, le=100), user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = await registry.recent(db, user.userid, limit)
    return {"data": [public_task(row) for row in rows]}


@router.get("/tasks/{task_id}")
async def get_task(task_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    task = await registry.get(db, user.userid, task_id)
    if task is None:
        raise HTTPException(404, "任务不存在")
    return {"data": public_task(task)}


@router.post("/tasks/{task_id}/stop")
async def stop_task(task_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        return {"data": await registry.stop(db, user.userid, task_id)}
    except LookupError as error:
        raise HTTPException(404, "任务不存在") from error


@router.get("/tasks/{task_id}/events")
async def task_events(task_id: str, user: User = Depends(get_current_user)):
    # The SSE response outlives the request session, so only borrow a
    # connection for the initial lookup.
    queue = registry.subscribe(task_id)
    try:
        async with AsyncSessionLocal() as db:
            task = await registry.get(db, user.userid, task_id)
    except BaseException:
        registry.unsubscribe(task_id, queue)
        raise
    if task is None:
        registry.unsubscribe(task_id, queue)
        raise HTTPException(404, "任务不存在")
    snapshot = public_task(task)

    async def stream():
        try:
            yield f"data: {json.dumps({'event': 'snapshot', 'data': snapshot}, ensure_ascii=False)}\n\n"
            if snapshot["status"] in TERMINAL:
                return
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), 15)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    continue
                if item is None:
                    break
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
        finally:
            registry.unsubscribe(task_id, queue)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.post("/screenshot")
async def screenshot(serial: str | None = Query(default=None), user: User = Depends(get_current_user)):
    try:
        content = await phone_adb.screenshot(serial)
        return Response(content=encode_jpeg(content), media_type="image/jpeg", headers={"Cache-Control": "no-store"})
    except (phone_adb.AdbError, PhoneAgentError) as error:
        raise HTTPException(503, str(error)) from error


async def _controller(requested: str) -> tuple[object, str | None]:
    mode = requested
    if mode == "auto":
        mode = "hid" if phone_link.link.connected else "adb"
    if mode == "hid":
        if not phone_link.link.connected:
            raise HTTPException(503, "ESP32-S3 未连接")
        return HidController(phone_link.link), None
    devices = [item for item in await phone_adb.devices() if item["state"] == "device"]
    if not devices:
        raise HTTPException(503, "没有已授权的手机")
    serial = devices[0]["serial"]
    width, height = await phone_adb.screen_size(serial)
    return AdbController(serial, width, height), serial


@router.post("/actions")
async def manual_action(
    data: ManualAction,
    controller: Literal["auto", "adb", "hid"] = Query(default="auto"),
    user: User = Depends(get_current_user),
):
    if registry.active() is not None:
        raise HTTPException(409, "任务运行中，请先停止再手动控制")
    try:
        target, _serial = await _controller(controller)
        if data.type == "tap":
            await target.tap(data.x, data.y)
        elif data.type == "swipe":
            await target.swipe(data.x, data.y, data.x2, data.y2, data.duration_ms)
        elif data.type == "type":
            await target.type(data.text)
        elif data.type == "key":
            await target.key(data.key)
        else:
            await asyncio.sleep(data.ms / 1000)
    except HTTPException:
        raise
    except PhoneInputError as error:
        raise HTTPException(422, str(error)) from error
    except (phone_adb.AdbError, phone_link.PhoneLinkError) as error:
        raise HTTPException(503, str(error)) from error
    return {"data": {"ok": True, "type": data.type}}
