from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from dependencies.auth import get_current_user
from models.user import User
from schemas.image import ImageGenerateRequest
from services.image_generation import generate_image, image_to_data_url
from services.upload_validation import read_upload
from schemas.image import ImageGenerateRequest
from pydantic import ValidationError
from PIL import Image, UnidentifiedImageError
import io
import asyncio
import logging
import aiohttp


router = APIRouter(prefix="/api/images", tags=["images"])

#文生图
@router.post("/generate")
async def generate_image_api(
    data: ImageGenerateRequest,
    current_user: User = Depends(get_current_user),
):
    try:
        image_url = await generate_image(data.prompt)
    except (RuntimeError, TimeoutError, aiohttp.ClientError, ValueError) as error:
        logging.getLogger(__name__).exception("图片生成失败")
        raise HTTPException(status_code=502, detail="图片服务未能完成请求，请检查服务状态；请勿连续重复提交") from error

    return {
        "message": "图片生成成功",
        "data": {
            "prompt": data.prompt,
            "image_url": image_url,
        },
    }

#图生图
@router.post("/edit")
async def edit_image(
    prompt: str = Form(...),
    images: list[UploadFile] = File(...),
    current_user: User = Depends(get_current_user),
):
    allowed_types = {"image/jpeg", "image/png", "image/webp"}
    try:
        prompt = ImageGenerateRequest(prompt=prompt).prompt
    except ValidationError as error:
        raise HTTPException(422, "图片描述需要 1—800 个字符") from error
    if not 1 <= len(images) <= 3:
        raise HTTPException(status_code=400, detail="请上传 1 到 3 张图片")

    image_data_urls = []
    for image in images:
        if image.content_type not in allowed_types:
            raise HTTPException(
                status_code=400,
                detail="仅支持 JPG、PNG、WebP 图片",
            )

        content = await read_upload(image, 10 * 1024 * 1024, detail="单张图片不能超过 10MB")
        try:
            def validate():
                with Image.open(io.BytesIO(content)) as decoded:
                    if decoded.format not in {"JPEG", "PNG", "WEBP"} or decoded.width * decoded.height > 25000000:
                        raise ValueError("图片格式或尺寸不受支持")
                    actual_type = Image.MIME[decoded.format]
                    decoded.verify()
                    return actual_type
            actual_type = await asyncio.to_thread(validate)
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as error:
            raise HTTPException(400, "图片损坏或尺寸过大，请上传有效的 JPG、PNG、WebP 图片") from error

        image_data_urls.append(
            image_to_data_url(content, actual_type)
        )

    try:
        image_url = await generate_image(prompt, image_data_urls)
    except (RuntimeError, TimeoutError, aiohttp.ClientError, ValueError) as error:
        logging.getLogger(__name__).exception("图片编辑失败")
        raise HTTPException(status_code=502, detail="图片服务未能完成请求，请检查服务状态；请勿连续重复提交") from error

    return {
        "message": "图片编辑成功",
        "data": {
            "prompt": prompt,
            "image_url": image_url,
        },
    }
