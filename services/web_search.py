import os
import asyncio
import re
import logging
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import aiohttp
from dotenv import load_dotenv



load_dotenv()

TAVILY_SEARCH_URL = "https://api.tavily.com/search"

class WebSearchError(RuntimeError):
    pass


TECH_HEADLINE = re.compile(
    r'科技|人工智能|芯片|半导体|航天|机器人|量子|计算机|大模型|通信|算法|算力|'
    r'英伟达|华为|微软|谷歌|台积电|英特尔|马斯克|操作系统|处理器|显卡|固件|'
    r'\b(?:AI|artificial intelligence|chips?|technology|tech|semiconductor|quantum|'
    r'robots?|robotics|spacecraft|spaceflight|software|hardware|firmware|computers?|'
    r'GPU|CPU|USB[- ]?C|smart dock|StarTech|OpenAI|DeepSeek|NVIDIA|Microsoft|'
    r'Google|TSMC|Intel|SpaceX|cybersecurity)\b',re.I)
logger = logging.getLogger('uvicorn.error')


def news_keywords(query):
    """Turn a conversational request into search terms without another LLM call.

    Preserve topic qualifiers; only remove request/time boilerplate. The same
    requested day is carried in structured date filters. Repeating an exact date
    in the text query biases general search towards calendar/horoscope pages.
    """
    topic = re.sub(
        r'帮我|麻烦|请问|请|查询|查看|联网|搜索|看看|看一下|给我|提供|总结|'
        r'最近一周|本周|今天|今日|昨天|昨日|最新|最近|近期|有什么|有哪些|几条|'
        r'[一二三四五六七八九十\d]+\s*条|新闻|资讯|热点|一下|的|[，。？！、\s]', ' ', query)
    topic = ' '.join(topic.split()) or '科技'
    if topic == '科技':
        topic = '科技 人工智能 芯片 航天'
    return f'{topic} 新闻'


async def web_search(query: str, *, _quick=True) -> list[dict]:
    api_key = os.getenv("TAVILY_API_KEY")

    if not api_key:
        raise WebSearchError("电脑端未配置联网搜索密钥")

    headers = {
        "Authorization": f"Bearer {api_key}",   # 身份验证：Bearer + key
        "Content-Type": "application/json"       # 告诉服务器：我发的是 JSON
    }

    payload = {
            "query": query,  # 搜索关键词
            "search_depth": "fast" if _quick else "basic",
            "max_results": 20,
            "language": "zh-cn"  # Prefer Chinese sources; never issue a second-language request.
    }
    from services.time_tool import get_current_time
    now=get_current_time()
    news=bool(re.search(r'新闻|资讯|热搜|热点',query))
    tech_news=news and bool(re.search(r'科技|人工智能|芯片|半导体',query))
    if news:
        payload.update(topic='news',include_published_date=True,filter_by_published_date=True)
        if re.search(r'今天|今日|昨天|昨日',query):
            start=now-timedelta(days=1) if re.search(r'昨天|昨日',query) else now
            payload.update(start_date=start.strftime('%Y-%m-%d'),end_date=(start+timedelta(days=1)).strftime('%Y-%m-%d'))
        else:
            payload['time_range']='week'
    if tech_news:
        payload['query']=news_keywords(query)

    timeout = aiohttp.ClientTimeout(total=8 if _quick else 15)

    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(TAVILY_SEARCH_URL,headers=headers,json=payload) as response:
                if response.status in (401,403):raise WebSearchError('联网搜索授权失败，请检查电脑端配置')
                if response.status in (429,432,433):raise WebSearchError('联网搜索额度或频率受限，请稍后重试')
                if response.status == 400:raise WebSearchError('联网搜索参数不被服务支持，请检查搜索配置（400）')
                response.raise_for_status()
                data = await response.json()
    except WebSearchError:
        raise
    except (aiohttp.ClientError,asyncio.TimeoutError) as error:
        raise WebSearchError('联网搜索连接失败或超时，请检查电脑网络') from error

    results = []
    if not isinstance(data,dict) or not isinstance(data.get('results',[]),list):
        raise WebSearchError('搜索接口返回格式异常，请稍后重试')
    rejected_topic = rejected_date = 0
    for item in data.get("results", []):
        if not isinstance(item,dict) or not all(isinstance(item.get(k,''),str) for k in ('url','title','content')):
            continue
        try:
            parsed=urlsplit(item.get('url',''))
            if parsed.scheme not in ('http','https') or not parsed.hostname:continue
        except ValueError:
            continue
        if tech_news:
            headline = item.get('title','')
            # Sidebars and related-story lists can contain AI terms on unrelated
            # pages. For the broad tech roundup require primary-headline evidence;
            # do not use keyword matches in scraped navigation as topic proof.
            if not TECH_HEADLINE.search(headline):
                rejected_topic += 1
                continue
        if news and (_quick or re.search(r'今天|今日|昨天|昨日',query)):
            try:
                published=item.get('published_date') or ''
                try:
                    stamp=parsedate_to_datetime(published)
                except (ValueError,TypeError):
                    stamp=datetime.fromisoformat(published.replace('Z','+00:00'))
                if stamp.tzinfo is None:stamp=stamp.replace(tzinfo=now.tzinfo)
                stamp=stamp.astimezone(now.tzinfo)
                expected=now.date()-timedelta(days=1) if re.search(r'昨天|昨日',query) else now.date()
                if stamp>now:
                    rejected_date += 1; continue
                if re.search(r'今天|今日|昨天|昨日',query) and stamp.date()!=expected:
                    rejected_date += 1; continue
                if _quick and stamp<now-timedelta(days=7):
                    rejected_date += 1; continue
            except (ValueError,TypeError,OverflowError):
                rejected_date += 1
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

    if news:
        logger.info('news_search mode=%s language=%s requested_limit=%s raw=%s kept=%s rejected_topic=%s rejected_date=%s',
                    'fast' if _quick else 'normal', 'zh',
                    payload['max_results'],len(data.get('results',[])),len(results),rejected_topic,rejected_date)
    return results[:5]
