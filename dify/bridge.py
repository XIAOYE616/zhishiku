"""Authenticated adapter for Dify's HTTP and external knowledge nodes."""
import hmac
import json
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import select, text

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')
SETTINGS_PATH = Path(__file__).parent / '.private' / 'bridge.json'
SETTINGS = json.loads(SETTINGS_PATH.read_text(encoding='utf-8'))
if len(SETTINGS.get('api_key', '')) < 32:
    raise RuntimeError('Dify bridge requires a generated API key.')
USER_ID = int(SETTINGS['user_id'])
KNOWLEDGE_ID = f'zhishiku-user-{USER_ID}'

from config.database import AsyncSessionLocal, async_engine
from models.knowledge import KnowledgeDocument
from services.time_tool import answer_simple_time_question, get_current_time
from services.web_search import web_search

async_engine.echo = False
logger = logging.getLogger(__name__)
auth = HTTPBearer(auto_error=False)
app = FastAPI(title='智识库 · Dify 接口桥', docs_url=None, redoc_url=None)


def authorize(credentials: HTTPAuthorizationCredentials | None = Depends(auth)):
    if credentials is None or not hmac.compare_digest(credentials.credentials, SETTINGS['api_key']):
        raise HTTPException(status_code=401, detail='Dify integration authentication failed.')


class ContextRequest(BaseModel):
    query: str = Field(min_length=1, max_length=8000)
    web_search: bool = False
    deep_mode: bool = False


class RetrievalSettings(BaseModel):
    top_k: int = Field(default=3, ge=1, le=10)
    score_threshold: float = Field(default=0, ge=0, le=1)


class RetrievalRequest(BaseModel):
    knowledge_id: str = Field(max_length=100)
    query: str = Field(max_length=8000)
    retrieval_setting: RetrievalSettings = Field(default_factory=RetrievalSettings)
    metadata_condition: dict | None = None


@app.get('/health')
async def health():
    async with AsyncSessionLocal() as db:
        await db.execute(text('SELECT 1'))
    return {'status': 'ok', 'service': 'zhishiku-dify', 'user_id': USER_ID}


@app.post('/context', dependencies=[Depends(authorize)])
async def context(data: ContextRequest):
    now = get_current_time()
    direct = answer_simple_time_question(data.query) or ''
    pieces = [f'当前北京时间：{now:%Y年%m月%d日 %H:%M:%S}。']
    sources = []
    warning = ''
    if data.web_search and not direct:
        if not os.getenv('TAVILY_API_KEY'):
            warning = '联网搜索未配置 Tavily 密钥，本次请依据已有资料回答，不要声称已联网。'
        else:
            try:
                results = await web_search(data.query)
                for index, item in enumerate(results, 1):
                    pieces.append(f"[联网来源 {index}] {item['title']}\n地址：{item['url']}\n摘要：{item['content'][:1600]}")
                    sources.append({'title': item['title'], 'url': item['url']})
                if not results:
                    warning = '联网搜索没有返回结果，请明确说明资料不足。'
            except Exception:
                logger.exception('Dify web search failed')
                warning = '联网搜索暂时不可用，本次请依据已有资料回答，不要声称已联网。'
    if warning:
        pieces.append(warning)
    if data.deep_mode:
        pieces.append('用户选择深度思考：先在内部梳理，再给出有依据、可执行的答案；不要输出内部推理过程。')
    return {'direct_answer': direct, 'context': '\n\n'.join(pieces), 'sources': sources, 'warning': warning}


@app.post('/retrieval', dependencies=[Depends(authorize)])
async def retrieval(data: RetrievalRequest):
    # Dify validates a newly registered API with an empty probe.
    if not data.knowledge_id and not data.query:
        return {'records': []}
    if data.knowledge_id != KNOWLEDGE_ID:
        raise HTTPException(status_code=404, detail='Knowledge base not found.')
    if not data.query.strip():
        return {'records': []}
    if data.metadata_condition:
        raise HTTPException(status_code=422, detail='Metadata filters are not supported by this adapter.')
    async with AsyncSessionLocal() as db:
        documents = (await db.execute(select(KnowledgeDocument).where(KnowledgeDocument.user_id == USER_ID))).scalars().all()
        if not documents:
            return {'records': []}
        names = {document.id: document.filename for document in documents}
        from services.hybrid_retriever import hybrid_search
        chunks = await hybrid_search(db, USER_ID, data.query, limit=data.retrieval_setting.top_k)
    records = []
    for index, chunk in enumerate(chunks):
        document_id = chunk['document_id']
        # Re-check ownership after the shared cache/vector retrieval.
        if document_id not in names:
            continue
        score = chunk.get('rerank_score')
        if score is None:
            distance = chunk.get('distance')
            score = 1 - float(distance) if distance is not None else 1 / (index + 1)
        score = max(0.0, min(1.0, float(score)))
        if score < data.retrieval_setting.score_threshold:
            continue
        records.append({
            'content': chunk['content'], 'score': score, 'title': names[document_id],
            'metadata': {'document_id': document_id, 'chunk_id': chunk['chunk_id'], 'user_id': USER_ID, 'matched_by': chunk.get('matched_by', [])},
        })
    return {'records': records}
