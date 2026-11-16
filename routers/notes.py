from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from config.database import get_db
from dependencies.auth import get_current_user
from models.user import User
from models.note import NoteIndexState, NoteRevision
from models.knowledge import KnowledgeDocument, KnowledgeChunk
from schemas.note import NoteCreate, NoteSave, NoteMove, NoteMeta, NoteRestore
from services import notes
from services.note_content import text_blocks

router = APIRouter(prefix="/api/pages", tags=["pages"])
search_router = APIRouter(prefix="/api/workspace", tags=["workspace"])


def dispatch(background):
    from services.note_index import dispatch_pending
    background.add_task(dispatch_pending)


@router.get("/tree")
async def tree(archived: bool = False, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    pages = await notes.owner_pages(db, user.userid, archived=archived)
    return {"data": [notes.page_metadata(p) for p in pages if bool(p.archived_at) == archived]}


@router.post("", status_code=201)
async def create(data: NoteCreate, background: BackgroundTasks, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    page = await notes.create_page(db, user.userid, data)
    dispatch(background)
    return {"data": await notes.page_payload(db, page)}


@router.get("/{page_id}")
async def get(page_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return {"data": await notes.page_payload(db, await notes.owned_page(db, user.userid, page_id))}


@router.put("/{page_id}")
async def save(page_id: str, data: NoteSave, background: BackgroundTasks, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    page = await notes.save_page(db, user.userid, page_id, data)
    dispatch(background)
    return {"data": await notes.page_payload(db, page)}


@router.patch("/{page_id}")
async def metadata(page_id: str, data: NoteMeta, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    page = await notes.owned_page(db, user.userid, page_id)
    page.is_favorite = data.is_favorite
    await db.commit()
    return {"data": notes.page_metadata(page)}


@router.post("/{page_id}/move")
async def move(page_id: str, data: NoteMove, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return {"data": notes.page_metadata(await notes.move_page(db, user.userid, page_id, data))}


@router.post("/{page_id}/archive")
async def archive(page_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return {"data": notes.page_metadata(await notes.archive_page(db, user.userid, page_id))}


@router.post("/{page_id}/unarchive")
async def unarchive(page_id: str, background: BackgroundTasks, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    page = await notes.archive_page(db, user.userid, page_id, restore=True)
    dispatch(background)
    return {"data": notes.page_metadata(page)}


@router.get("/{page_id}/revisions")
async def revisions(page_id: str, offset: int = Query(0, ge=0), user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await notes.owned_page(db, user.userid, page_id, archived=True)
    rows = (await db.scalars(select(NoteRevision).where(NoteRevision.page_id == page_id).order_by(NoteRevision.revision.desc()).offset(offset).limit(30))).all()
    return {"data": [{"revision": r.revision, "title": r.title, "created_at": r.created_at.isoformat()} for r in rows], "next_offset": offset + 30 if len(rows) == 30 else None}


@router.get("/{page_id}/revisions/{revision}")
async def revision(page_id: str, revision: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await notes.owned_page(db, user.userid, page_id, archived=True)
    row = await db.scalar(select(NoteRevision).where(NoteRevision.page_id == page_id, NoteRevision.revision == revision))
    if not row:
        raise HTTPException(404, "版本不存在")
    return {"data": {"page_id": page_id, "revision": row.revision, "title": row.title, "body_json": row.body_json, "created_at": row.created_at.isoformat()}}


@router.post("/{page_id}/restore")
async def restore(page_id: str, data: NoteRestore, background: BackgroundTasks, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    snapshot = (await revision(page_id, data.revision, user, db))["data"]
    page = await notes.save_page(db, user.userid, page_id, NoteSave(base_revision=data.base_revision, title=snapshot["title"], body_json=snapshot["body_json"]))
    dispatch(background)
    return {"data": await notes.page_payload(db, page)}


@router.post("/{page_id}/reindex")
async def retry_index(page_id: str, background: BackgroundTasks, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await notes.lock_workspace(db,user.userid)
    page = await notes.owned_page(db, user.userid, page_id,locked=True)
    await notes.queue_index(db, page)
    await db.commit()
    dispatch(background)
    return {"data": await notes.page_payload(db, page)}


@search_router.get("/search")
async def search(q: str = Query("", max_length=200), source: str = Query("all", pattern="^(all|page|file)$"), offset: int = Query(0, ge=0), user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    query = q.strip().lower()
    found = []
    if source != "file":
        for page in await notes.owner_pages(db, user.userid):
            if not query or query in page.title.lower() or query in page.body_text.lower():
                blocks = text_blocks(page.body_json)
                block = next(((bid, text) for bid, text in blocks if query in text.lower()), blocks[0] if blocks else (None, ""))
                found.append({"source_type": "page", "page_id": page.id, "title": page.title, "block_id": block[0], "excerpt": block[1][:240], "updated_at": page.updated_at.isoformat(), "title_match": query in page.title.lower()})
    if source != "page":
        stmt = select(KnowledgeDocument).where(KnowledgeDocument.user_id == user.userid)
        if query:
            matching = select(KnowledgeChunk.document_id).where(KnowledgeChunk.content.contains(q.strip(), autoescape=True))
            stmt = stmt.where(KnowledgeDocument.filename.contains(q.strip(), autoescape=True) | KnowledgeDocument.id.in_(matching))
        for doc in (await db.scalars(stmt)).all():
            chunk = await db.scalar(select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc.id).order_by(KnowledgeChunk.chunk_index).limit(1))
            found.append({"source_type": "file", "document_id": doc.id, "title": doc.filename, "excerpt": chunk.content[:240] if chunk else "资料处理中或暂无文本", "updated_at": doc.created_at.isoformat(), "title_match": query in doc.filename.lower()})
    found.sort(key=lambda r: (r["title_match"], r["updated_at"]), reverse=True)
    return {"data": found[offset:offset + 30], "next_offset": offset + 30 if len(found) > offset + 30 else None}
