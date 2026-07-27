import os

import aiohttp
from dotenv import load_dotenv



load_dotenv()

TAVILY_SEARCH_URL = "https://api.tavily.com/search"


async def web_search(query: str) -> list[dict]:
    api_key = os.getenv("TAVILY_API_KEY")

    if not api_key:
        raise RuntimeError("没有读取到 TAVILY_API_KEY")

    headers = {
        "Authorization": f"Bearer {api_key}",   # 身份验证：Bearer + key
        "Content-Type": "application/json"       # 告诉服务器：我发的是 JSON
    }

    payload = {
            "query": query,  # 搜索关键词
            "search_depth": "basic",  # 深度：basic（快）/ advanced（全但慢）
            "max_results": 5  # 最多返回 5 条结果
    }


    timeout = aiohttp.ClientTimeout(total=15)     #整个请求最多等 15 秒，超过就抛异常。防止网络卡死一直挂着

    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(
            TAVILY_SEARCH_URL,
            headers=headers,
            json=payload
        ) as response:
            response.raise_for_status()
            data = await response.json()

    results = []

    for item in data.get("results", []):
        results.append(
            {
                "title": item.get("title", ""),
                "url": item.get("url", ""),
                "content": item.get("content", "")
            }
        )

    return results