"""Small plain-text HTTP protocol for CSK6; independent of web SSE chat."""
import asyncio
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from config.database import get_db
from services import device_bridge as bridge

router = APIRouter(prefix="/api/device", tags=["device"])
logger = logging.getLogger(__name__)
request_gate = asyncio.Semaphore(2)


def device_user(x_device_key: str | None = Header(default=None)):
    try:
        return bridge.authenticate_device(x_device_key)
    except PermissionError as error:
        raise HTTPException(401, str(error)) from error
    except bridge.DeviceBridgeError as error:
        raise HTTPException(503, str(error)) from error


@router.get("/health")
def health():
    return {"service": "zhishiku-device", "protocol": 1}


@router.get("/agenda", response_class=PlainTextResponse)
async def agenda(user_id=Depends(device_user), db: AsyncSession = Depends(get_db)):
    from services import plans
    return PlainTextResponse(plans.device_text(await plans.overview(db, user_id)), headers={"Cache-Control": "no-store"})


@router.get("/agenda/items")
async def agenda_items(user_id=Depends(device_user), db: AsyncSession = Depends(get_db)):
    from services import plans
    from fastapi.responses import JSONResponse
    return JSONResponse(plans.device_items(await plans.overview(db, user_id)), headers={"Cache-Control": "no-store"})


class DevicePlanCompletion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_revision: int = Field(ge=1)
    completed: bool


@router.patch("/agenda/{task_id}")
async def agenda_complete(task_id: str, data: DevicePlanCompletion, user_id=Depends(device_user), db: AsyncSession = Depends(get_db)):
    from services import plans
    return plans.payload(await plans.change(db, user_id, task_id, data))


@router.post("/capture", response_class=PlainTextResponse)
async def capture(request: Request, user_id=Depends(device_user), db: AsyncSession = Depends(get_db)):
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "image/jpeg":
        return PlainTextResponse("请发送 JPEG 图片", status_code=415)
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > bridge.MAX_IMAGE_BYTES:
            return PlainTextResponse("图片超过512KB", status_code=413)
        content.extend(chunk)
    try:
        bridge.validate_jpeg(bytes(content))
    except ValueError as error:
        return PlainTextResponse(str(error), status_code=422)
    async with request_gate:
        try:
            async with asyncio.timeout(75):
                description = await bridge.describe_image(bytes(content))
                answer = await bridge.answer_with_knowledge(db, user_id, description, image_description=description)
                return PlainTextResponse(answer)
        except bridge.DeviceBridgeError as error:
            return PlainTextResponse(str(error), status_code=503)
        except TimeoutError:
            return PlainTextResponse("识图或知识库处理超时，请稍后重试", status_code=504)
        except Exception:
            # Do not expose provider exception strings, keys or image data to the device.
            logger.warning("设备识图处理失败，请检查电脑端服务配置")
            return PlainTextResponse("电脑端识图服务暂不可用，请检查模型和知识库配置", status_code=502)


class DeviceQuestion(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


@router.post("/chat", response_class=PlainTextResponse)
async def chat(data: DeviceQuestion, user_id=Depends(device_user), db: AsyncSession = Depends(get_db)):
    async with request_gate:
        try:
            async with asyncio.timeout(75):
                return PlainTextResponse(await bridge.answer_with_knowledge(db, user_id, data.message))
        except bridge.DeviceBridgeError as error:
            return PlainTextResponse(str(error), status_code=503)
        except TimeoutError:
            return PlainTextResponse("知识库处理超时，请稍后重试", status_code=504)
        except Exception:
            logger.warning("设备问答处理失败，请检查电脑端服务配置")
            return PlainTextResponse("知识库服务暂不可用", status_code=502)
