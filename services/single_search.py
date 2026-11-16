"""One public search request, basic validation, then evidence for the answer prompt.

No model-based query rewrite, evidence judging, language fallback or retry loop.
Private conversation history stays in the final answer prompt, not this cache.
"""
import logging
from urllib.parse import urlsplit

from services.time_tool import get_current_time
from services.tool_cache import cached_tool
from services.web_search import web_search, WebSearchError

logger = logging.getLogger('uvicorn.error')


def basic_results(rows):
    if not isinstance(rows,list):raise WebSearchError('搜索接口返回格式异常，请稍后重试')
    selected=[];seen=set()
    for row in rows:
        if not isinstance(row,dict) or not all(isinstance(row.get(k,''),str) for k in ('title','url','content')):
            continue
        try:
            url=urlsplit(row.get('url',''))
            if url.scheme not in ('http','https') or not url.hostname:continue
            key=url._replace(fragment='').geturl()
        except ValueError:
            continue
        if key in seen or not row.get('title','').strip():continue
        seen.add(key)
        selected.append({**row,'url':key,'content':row.get('content','')[:2000]})
    return selected[:5]


async def search_with_context(question, context, search=None, *, cache_scope=None):
    # Keep the former call shape for clients; context is consumed by the final
    # answering model. Do not upload private history for an extra search decision.
    query=question.strip()[:1000]
    if not query:return [],{'query':query,'searched':False,'attempts':0,'enough':False,'cache_hit':False}
    provider=search or web_search
    async def load():
        rows=await provider(query)
        return {'results':basic_results(rows),'candidates':len(rows)}
    if cache_scope is None:
        bundle=await load();cached=False
    else:
        bundle,cached=await cached_tool('single-web-search',{'policy':'one-zh-request-v1',
            'query':query,'owner':str(cache_scope),'date':get_current_time().date().isoformat(),'language':'zh'},
            load,lambda value:180 if value.get('results') else 15)
    selected=basic_results(bundle.get('results',[]))
    diagnostics={'query':query,'searched':True,'attempts':0 if cached else 1,
                 'enough':bool(selected),'cache_hit':cached,'assessment':'basic_only'}
    logger.info('single_web_search attempts=%s candidates=%s selected=%s cache_hit=%s assessment=basic_only',
                diagnostics['attempts'],bundle.get('candidates',0),len(selected),int(cached))
    return selected,diagnostics
