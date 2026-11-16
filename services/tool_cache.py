"""Short-lived public-tool cache, with in-process coalescing of concurrent calls."""
import asyncio
import hashlib
import json
from services.cache import get_cache_client

_inflight={}

async def cached_tool(namespace, parameters, loader, ttl=300):
    key='tool:v1:'+namespace+':'+hashlib.sha256(json.dumps(parameters,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    try:
        raw=await asyncio.wait_for(get_cache_client().get(key),.4)
        if raw:
            value=json.loads(raw)
            if isinstance(value,dict):return value,True
    except Exception:
        pass # A cache outage must not block the actual tool.
    local_key=(id(asyncio.get_running_loop()),key)
    if local_key in _inflight:return await asyncio.shield(_inflight[local_key]),True
    async def load():
        value=await loader()
        try:
            expires = ttl(value) if callable(ttl) else ttl
            await asyncio.wait_for(get_cache_client().set(key,json.dumps(value,ensure_ascii=False),ex=expires),.4)
        except Exception:pass
        return value
    task=asyncio.create_task(load());_inflight[local_key]=task
    def cleanup(done):
        _inflight.pop(local_key,None)
        if not done.cancelled():done.exception() # retrieve exceptions after a disconnected waiter
    task.add_done_callback(cleanup)
    return await asyncio.shield(task),False
