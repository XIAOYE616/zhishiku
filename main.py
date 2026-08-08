from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from config.database import async_engine
from models.user import Base
from routers import chat, conversation, image, knowledge, message, user
from models import conversation_summary
from models.knowledge_graph import KnowledgeEntity, KnowledgeRelation
from models.knowledge_task import KnowledgeTask
from starlette.concurrency import run_in_threadpool

from services.embedding import get_embedding_model
from services.reranker import get_reranker

app = FastAPI(title="智识库 API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:5174",
        "http://localhost:5174",
        "null",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Knowledge-Sources"],
)


async def create_tables() -> None:
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


@app.on_event("startup")
async def startup_event() -> None:
    await create_tables()

    print("Loading embedding model...")
    await run_in_threadpool(get_embedding_model)

    print("Loading reranker model...")
    await run_in_threadpool(get_reranker)

    print("AI models are ready.")


app.include_router(user.router)
app.include_router(chat.router)
app.include_router(conversation.router)
app.include_router(message.router)
app.include_router(knowledge.router)
app.include_router(image.router)

# The backend serves the frontend so browser calls to /api stay same-origin.
frontend_dir = Path(__file__).resolve().parent / "frontend"
app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
