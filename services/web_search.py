import os
import asyncio
import re
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import aiohttp
from dotenv import load_dotenv



load_dotenv()

TAVILY_SEARCH_URL = "https://api.tavily.com/search"

class WebSearchError(RuntimeError):
    pass


TECH_TERMS = re.compile(r'科技|人工智能|芯片|半导体|航天|机器人|量子|计算机|大模型|通信|算法|算力|\b(?:AI|artificial intelligence|chips?|technology|tech|semiconductor|quantum|robots?|space|software|GPU)\b', re.I)


async def web_search(query: str, *, _english_tech=False) -> list[dict]:
    api_key = os.getenv("TAVILY_API_KEY")

    if not api_key:
        raise WebSearchError("电脑端未配置联网搜索密钥")

    headers = {
        "Authorization": f"Bearer {api_key}",   # 身份验证：Bearer + key
        "Content-Type": "application/json"       # 告诉服务器：我发的是 JSON
    }

    payload = {
            "query": query,  # 搜索关键词
            "search_depth": "basic",  # 深度：basic（快）/ advanced（全但慢）
            "max_results": 5  # 最多返回 5 条结果
    }
    from services.time_tool import get_current_time
    now=get_current_time()
    news=bool(re.search(r'新闻|资讯|热搜',query))
    tech_news=news and bool(re.search(r'科技|人工智能|芯片|半导体',query))
    broad_tech_news = tech_news and not re.sub(
        r'帮我|请|查询|查看|联网|搜索|最近一周|本周|今天|今日|最新|最近|近期|科技|人工智能|芯片|半导体|新闻|资讯|看看|总结|一下|给我|的|[，。？！、\s]', '', query)
    if news:
        payload.update(topic='news',include_published_date=True,filter_by_published_date=True)
        if re.search(r'今天|今日',query):
            payload.update(start_date=now.strftime('%Y-%m-%d'),end_date=(now+timedelta(days=1)).strftime('%Y-%m-%d'))
        else:
            payload['time_range']='week'
    if re.search(r'今天|今日|最新|最近|实时',query):
        payload['query']=f'{now:%Y年%m月%d日} {query}'
    if broad_tech_news:
        # The news index often treats conversational Chinese as a broad news feed.
        # First use a focused Chinese web query; supplement with English tech news.
        if _english_tech:
            payload.update(topic='news',query=f'{now:%Y-%m-%d} technology news artificial intelligence semiconductor space')
        else:
            payload.update(topic='general',country='china',language='zh-cn',filter_by_language=True,
                           query=f'{now:%Y年%m月%d日} 科技新闻 人工智能 芯片 航天',max_results=8)


    timeout = aiohttp.ClientTimeout(total=15)     #整个请求最多等 15 秒，超过就抛异常。防止网络卡死一直挂着

    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(TAVILY_SEARCH_URL,headers=headers,json=payload) as response:
                if response.status in (401,403):raise WebSearchError('联网搜索授权失败，请检查电脑端配置')
                if response.status in (429,432,433):raise WebSearchError('联网搜索额度或频率受限，请稍后重试')
                response.raise_for_status()
                data = await response.json()
    except WebSearchError:
        raise
    except (aiohttp.ClientError,asyncio.TimeoutError) as error:
        raise WebSearchError('联网搜索连接失败或超时，请检查电脑网络') from error

    results = []

    for item in data.get("results", []):
        if urlsplit(item.get('url','')).scheme not in ('http','https'):
            continue
        if tech_news and not TECH_TERMS.search(item.get('title','')+' '+item.get('content','')):
            continue
        if news and re.search(r'今天|今日',query):
            try:
                published=item.get('published_date') or ''
                try:
                    stamp=parsedate_to_datetime(published)
                except (ValueError,TypeError):
                    stamp=datetime.fromisoformat(published.replace('Z','+00:00'))
                if stamp.tzinfo is None:stamp=stamp.replace(tzinfo=now.tzinfo)
                stamp=stamp.astimezone(now.tzinfo)
                if stamp.date()!=now.date() or stamp>now:continue
            except (ValueError,TypeError,OverflowError):
                continue
        results.append(
            {
                "title": item.get("title", ""),
                "url": item.get("url", ""),
                "content": item.get("content", "")[:2000],
                "published_date": item.get('published_date'),
                "retrieved_at": now.isoformat(),
            }
        )

    if broad_tech_news and not _english_tech and len(results)<3:
        try:
            extra=await web_search(query,_english_tech=True)
        except WebSearchError:
            if not results:raise
            extra=[]
        seen={urlsplit(r['url'])._replace(fragment='').geturl() for r in results}
        for item in extra:
            key=urlsplit(item['url'])._replace(fragment='').geturl()
            if key not in seen:results.append(item);seen.add(key)
    return results[:5]
