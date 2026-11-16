import json
import os
from hashlib import sha256

from dotenv import load_dotenv
from redis.asyncio import Redis, from_url
from redis.exceptions import RedisError


load_dotenv()

_cache_client: Redis | None = None


async def close_cache_client():
    global _cache_client
    client,_cache_client=_cache_client,None
    if client is not None:
        await client.aclose()


def get_cache_client() -> Redis:
    global _cache_client

    if _cache_client is None:
        redis_url = os.getenv(
            "REDIS_CACHE_URL",
            "redis://127.0.0.1:6379/2"
        )

        _cache_client = from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=3,
        )

    return _cache_client


def make_rag_cache_key(user_id: int, question: str, scope_key: str | None = None) -> str:
    normalized_question = " ".join(
        question.strip().lower().split()
    )

    question_hash = sha256(
        normalized_question.encode("utf-8")
    ).hexdigest()

    if scope_key is None:
        return f"rag:v3:user:{user_id}:query:{question_hash}"
    scope_hash = sha256(scope_key.encode()).hexdigest()
    return f"rag:v3:user:{user_id}:scope:{scope_hash}:query:{question_hash}"


async def get_rag_cache(
    user_id: int,
    question: str,
    scope_key: str | None = None
) -> list[dict] | None:
    try:
        cache_client = get_cache_client()
        cache_key = make_rag_cache_key(user_id, question, scope_key)

        cached_value = await cache_client.get(cache_key)

        if cached_value is None:
            return None

        chunks = json.loads(cached_value)
        if not isinstance(chunks, list) or any(not isinstance(c, dict) or
            not isinstance(c.get("content"), str) or not isinstance(c.get("chunk_id"), (str, int))
            for c in chunks):
            return None
        return chunks

    except (RedisError, json.JSONDecodeError):
        return None


async def set_rag_cache(
    user_id: int,
    question: str,
    chunks: list[dict],
    scope_key: str | None = None
) -> None:
    try:
        cache_client = get_cache_client()
        cache_key = make_rag_cache_key(user_id, question, scope_key)

        ttl_seconds = int(
            os.getenv("RAG_CACHE_TTL_SECONDS", "300")
        )

        await cache_client.set(
            cache_key,
            json.dumps(chunks, ensure_ascii=False),
            ex=ttl_seconds
        )

    except RedisError:
        pass


async def invalidate_user_rag_cache(user_id: int) -> None:
    """Remove a user's cached retrievals after their knowledge base changes."""
    try:
        cache_client = get_cache_client()
        keys = []
        for version in (1, 2, 3):
            keys.extend([key async for key in cache_client.scan_iter(match=f"rag:v{version}:user:{user_id}:*")])

        if keys:
            await cache_client.delete(*keys)

    except RedisError:
        # Cache failures must not block knowledge-base uploads or deletes.
        pass
