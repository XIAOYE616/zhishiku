import asyncio
import base64
import io
import json
import logging
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config.database import get_db
from crud.conversation import get_conversation_by_id
from crud.conversation_summary import (
    get_conversation_summary,
    save_conversation_summary,
)
from crud.message import create_message, get_messages
from dependencies.auth import get_current_user
from models.chat import Message
from models.user import User
from models.knowledge import KnowledgeDocument
from schemas.chat import Chat, RegenerateChat
from services.context_compressor import split_history
from services.llm import (
    DEEP_MODEL,
    FLASH_MODEL,
    LocalLLMUnavailableError,
    ask_llm,
    ensure_local_llm_ready,
    stream_llm,
    summarize_conversation,
)
from fastapi.responses import Response, StreamingResponse
from services.rag import build_knowledge_context, retrieve_knowledge
from services.time_tool import get_current_time
from services.web_search import web_search
from services.word_export import markdown_to_docx
from services.hybrid_retriever import hybrid_search
from services.notes import resolve_scope
from models.note import NotePage
from services.graph_rag import retrieve_graph_context

#路由
router = APIRouter(
    prefix="/api/chat",
    tags=["chat"]
)

logger = logging.getLogger("uvicorn.error")


from services.chat_service import (elapsed_ms, log_chat_timing, require_local_llm, get_knowledge_sources, encode_knowledge_sources, build_conversation_context, prepare_chat)
from services.conversation_lock import guarded_chat
from services.chat_service import memory_status_header

@router.post("")
@guarded_chat
async def chat(
    data: Chat,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    conversation, llm_messages, knowledge_sources, timings, request_started_at = await prepare_chat(data, current_user, db)
    history = await get_messages(db, conversation.id)
    user_message = next(message for message in reversed(history) if message.role == "user")
    model = DEEP_MODEL if data.mode == "deep" else FLASH_MODEL
    llm_started_at = time.perf_counter()
    answer = await ask_llm(llm_messages, model, deep_mode=data.mode == "deep", doc_mode=data.doc_mode)
    timings["llm_ms"] = elapsed_ms(llm_started_at)
    save_started_at = time.perf_counter()
    assistant_message = await create_message(db, conversation.id, "assistant", answer, sources=knowledge_sources)
    timings["save_ms"] = elapsed_ms(save_started_at)
    timings["total_ms"] = elapsed_ms(request_started_at)
    log_chat_timing(conversation.id, timings)
    return {
        "message": "聊天成功", "conversation_id": conversation.id,
        "user_message_id": user_message.id, "assistant_message_id": assistant_message.id,
        "answer": answer, "sources": knowledge_sources, "memory_status": memory_status_header(timings),
        "intent":getattr(timings,'route','normal'),
    }

#流式回复
@router.post("/stream")
@guarded_chat
async def chat_stream(
    data: Chat,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    conversation, llm_messages, knowledge_sources, timings, request_started_at = await prepare_chat(data, current_user, db)
    model = DEEP_MODEL if data.mode == "deep" else FLASH_MODEL
    model_started_at=time.perf_counter()
    upstream = stream_llm(llm_messages, model, deep_mode=data.mode == "deep", doc_mode=data.doc_mode)
    try:
        # Fail before sending HTTP 200 if the model rejects the request or
        # disconnects before producing text. Existing plain-text clients work.
        first = await anext(upstream)
        timings['model_first_token_ms']=elapsed_ms(model_started_at)
        timings['first_token_ms']=elapsed_ms(request_started_at)
    except StopAsyncIteration as error:
        await upstream.aclose()
        raise HTTPException(502, "模型未返回正文，请稍后重试") from error
    except LocalLLMUnavailableError as error:
        await upstream.aclose()
        raise HTTPException(503, str(error)) from error

    async def generate():
        answer_parts = []
        model = DEEP_MODEL if data.mode == "deep" else FLASH_MODEL

        try:
            async def parts():
                yield first
                async for part in upstream:
                    yield part
            async for content in parts():
                if "first_token_ms" not in timings:
                    timings["model_first_token_ms"] = elapsed_ms(model_started_at)
                    timings["first_token_ms"] = elapsed_ms(request_started_at)

                answer_parts.append(content)
                yield content

            answer = "".join(answer_parts)
            save_started_at = time.perf_counter()
            await create_message(
                db,
                conversation.id,
                "assistant",
                answer,
                sources=knowledge_sources
            )
            timings["save_ms"] = elapsed_ms(save_started_at)
        finally:
            await upstream.aclose()
            timings["stream_ms"] = elapsed_ms(model_started_at)
            timings["total_ms"] = elapsed_ms(request_started_at)
            log_chat_timing(conversation.id, timings)

    return StreamingResponse(
        generate(),
        media_type="text/plain; charset=utf-8",
        headers={
            "X-Knowledge-Sources": encode_knowledge_sources(knowledge_sources),
            "X-Memory-Status": memory_status_header(timings),
            "X-Response-Route":getattr(timings,'route','normal'),
            "X-Intent-Routing":"disabled",
            "X-Web-Search-Policy":"single",
            "X-Web-Search-Attempts":str(int(timings.get('web_attempts',0))),
            "X-News-Summary":"not_needed",
            "X-Tool-Cache-Hit":str(int(timings.get('web_cache_hit',0))),
            "X-Fast-Reply":"0",
        }
    )


@router.post("/regenerate")
async def regenerate_chat(
    data: RegenerateChat,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """重新生成当前会话最后一条用户消息，不重复写入用户消息。"""
    return await chat_stream(
        Chat(
            conversation_id=data.conversation_id,
            message="",
            mode=data.mode,
            use_web=data.use_web,
            use_graph=data.use_graph,
            doc_mode=data.doc_mode,
            scope=data.scope,
            regenerate=True,
            knowledge_mode=data.knowledge_mode,
            memory_enhanced=data.memory_enhanced,
        ),
        current_user,
        db
    )


class ExportWordRequest(BaseModel):
    markdown: str = Field(max_length=200000)
    filename: str | None = Field(default=None, max_length=160)


@router.post("/export-word")
async def export_word(
    data: ExportWordRequest,
    current_user: User = Depends(get_current_user),
):
    """把 Markdown 文档内容转换为 Word(.docx) 文件下载。"""
    if not data.markdown.strip():
        raise HTTPException(status_code=400, detail="缺少文档内容")

    doc_bytes = await asyncio.to_thread(
        markdown_to_docx, data.markdown, data.filename
    )
    safe_name = ((data.filename or "").strip() or "智识库文档").replace("/", "_").replace("\\", "_")
    from urllib.parse import quote
    return Response(
        content=doc_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(f'{safe_name}.docx')}"
        },
    )
