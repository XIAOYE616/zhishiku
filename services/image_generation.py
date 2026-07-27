import base64
import os

import aiohttp
from dotenv import load_dotenv


load_dotenv()

IMAGE_GENERATION_URL = (
    "https://dashscope.aliyuncs.com/api/v1/services/aigc/"
    "multimodal-generation/generation"
)
IMAGE_MODEL = "qwen-image-2.0"


async def generate_image(
    prompt: str,
    image_data_urls: list[str] | None = None,
) -> str:
    api_key = os.getenv("QWEN_API_KEY")
    if not api_key:
        raise RuntimeError("没有读取到 QWEN_API_KEY")

    content = []
    for image_data_url in image_data_urls or []:
        content.append({"image": image_data_url})
    content.append({"text": prompt})

    payload = {
        "model": IMAGE_MODEL,
        "input": {
            "messages": [
                {
                    "role": "user",
                    "content": content,
                }
            ]
        },
        "parameters": {
            "n": 1,
            "size": "1024*1024",
            "prompt_extend": True,
            "watermark": False,
        },
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    timeout = aiohttp.ClientTimeout(total=180)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(
            IMAGE_GENERATION_URL,
            headers=headers,
            json=payload,
        ) as response:
            data = await response.json()
            if response.status >= 400:
                raise RuntimeError(_error_message(data, "图片生成请求失败"))

    return _result_url(data)


def image_to_data_url(content: bytes, content_type: str) -> str:
    encoded_image = base64.b64encode(content).decode("utf-8")
    return f"data:{content_type};base64,{encoded_image}"


def _result_url(data: dict) -> str:
    try:
        return data["output"]["choices"][0]["message"]["content"][0]["image"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError(_error_message(data, "百炼没有返回图片地址"))


def _error_message(data: dict, fallback: str) -> str:
    return data.get("message") or data.get("code") or fallback
