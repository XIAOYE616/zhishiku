from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from dependencies.auth import get_current_user
from models.user import User
from schemas.image import ImageGenerateRequest
from services.image_generation import generate_image, image_to_data_url


router = APIRouter(prefix="/api/images", tags=["images"])

#文生图
@router.post("/generate")
async def generate_image_api(
    data: ImageGenerateRequest,
    current_user: User = Depends(get_current_user),
):
    try:
        image_url = await generate_image(data.prompt)
    except (RuntimeError, TimeoutError) as error:
        raise HTTPException(status_code=502, detail=str(error))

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
    if not 1 <= len(images) <= 3:
        raise HTTPException(status_code=400, detail="请上传 1 到 3 张图片")

    image_data_urls = []
    for image in images:
        if image.content_type not in allowed_types:
            raise HTTPException(
                status_code=400,
                detail="仅支持 JPG、PNG、WebP 图片",
            )

        content = await image.read()
        if not content:
            raise HTTPException(status_code=400, detail="图片不能为空")
        if len(content) > 10 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="单张图片不能超过 10MB")

        image_data_urls.append(
            image_to_data_url(content, image.content_type)
        )

    try:
        image_url = await generate_image(prompt, image_data_urls)
    except (RuntimeError, TimeoutError) as error:
        raise HTTPException(status_code=502, detail=str(error))

    return {
        "message": "图片编辑成功",
        "data": {
            "prompt": prompt,
            "image_url": image_url,
        },
    }
