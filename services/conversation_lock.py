"""Redis lease shared by web and desktop-device workers; fail closed if unavailable."""
import asyncio
import functools
import inspect
import secrets
from contextlib import asynccontextmanager, suppress

from fastapi import HTTPException
from starlette.responses import StreamingResponse
from services.cache import get_cache_client


@asynccontextmanager
async def conversation_lease(user_id, conversation_id):
    redis = get_cache_client()
    key = f"chat:lease:{user_id}:{conversation_id}"
    token = secrets.token_hex(24)
    try:
        acquired = await redis.set(key, token, nx=True, ex=600)
    except Exception as error:
        raise HTTPException(503, "会话锁服务不可用，请检查 Redis") from error
    if not acquired:
        raise HTTPException(409, "该会话正在回答，请稍后重试")
    state = {'owner': asyncio.current_task()}
    async def renew():
        while True:
            await asyncio.sleep(30)
            try:
                ok = await redis.eval("if redis.call('get',KEYS[1]) == ARGV[1] then return redis.call('expire',KEYS[1],600) else return 0 end", 1, key, token)
            except Exception:
                ok = False
            if not ok:
                state['owner'].cancel()
                return
    heartbeat = asyncio.create_task(renew())
    try:
        yield state
    finally:
        heartbeat.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await heartbeat
        with suppress(Exception):
            await redis.eval("if redis.call('get',KEYS[1]) == ARGV[1] then return redis.call('del',KEYS[1]) else return 0 end", 1, key, token)


def guarded_chat(function):
    """Hold the lease through the last streamed byte and assistant commit."""
    signature = inspect.signature(function)
    @functools.wraps(function)
    async def wrapped(*args, **kwargs):
        bound = signature.bind(*args, **kwargs)
        bound.apply_defaults()
        lease = conversation_lease(bound.arguments['current_user'].userid, bound.arguments['data'].conversation_id)
        state = await lease.__aenter__()
        try:
            result = await function(*args, **kwargs)
        except BaseException:
            await lease.__aexit__(None, None, None)
            raise
        if isinstance(result, StreamingResponse):
            original = result.body_iterator
            async def stream():
                state['owner'] = asyncio.current_task()
                try:
                    async for part in original:
                        yield part
                finally:
                    await lease.__aexit__(None, None, None)
            result.body_iterator = stream()
            return result
        await lease.__aexit__(None, None, None)
        return result
    return wrapped
