from datetime import datetime
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from models.user import User
from models.note import NotePage, NoteRevision, NoteIndexState
from services.note_content import validate_body, body_text, empty_body
from services.knowledge_revision import bump_revision


async def owned_page(db, user_id, page_id, archived=False, locked=False):
    stmt = select(NotePage).where(NotePage.id == page_id, NotePage.user_id == user_id)
    if locked:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    page = await db.scalar(stmt)
    if page is None or (page.archived_at and not archived):
        raise HTTPException(404, "页面不存在或已归档")
    return page


async def lock_workspace(db, user_id):
    # Serialize tree mutations per owner, including concurrent cross-moves.
    await db.scalar(select(User).where(User.userid == user_id).with_for_update())


async def owner_pages(db, user_id, archived=False, locked=False):
    stmt = select(NotePage).where(NotePage.user_id == user_id)
    if not archived:
        stmt = stmt.where(NotePage.archived_at.is_(None))
    if locked:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return list((await db.scalars(stmt.order_by(NotePage.sort_order, NotePage.created_at))).all())


def descendants(pages, page_id):
    found = {page_id}
    while True:
        added = {p.id for p in pages if p.parent_id in found} - found
        if not added:
            return found
        found.update(added)


def page_metadata(page):
    return {"id": page.id, "parent_id": page.parent_id, "title": page.title,
            "sort_order": page.sort_order, "is_favorite": page.is_favorite,
            "revision": page.revision, "archived_at": page.archived_at.isoformat() if page.archived_at else None,
            "updated_at": page.updated_at.isoformat(), "archive_group": page.archive_group}


async def page_payload(db, page):
    state = await db.get(NoteIndexState, page.id)
    return {**page_metadata(page), "body_json": page.body_json, "schema_version": page.schema_version,
            "index": {"status": state.status, "indexed_revision": state.indexed_revision,
                      "requested_revision": state.requested_revision, "error": state.error} if state else None}


async def queue_index(db, page):
    await bump_revision(db,page.user_id)
    state = await db.get(NoteIndexState, page.id)
    if not state:
        state = NoteIndexState(page_id=page.id, requested_revision=page.revision)
        db.add(state)
    state.requested_revision = page.revision
    state.status, state.error, state.attempts = "queued", None, 0
    state.dispatched_at = None
    state.updated_at = datetime.now()


async def create_page(db, user_id, data):
    await lock_workspace(db, user_id)
    if data.parent_id:
        await owned_page(db, user_id, data.parent_id, locked=True)
    body = validate_body(data.body_json or empty_body())
    siblings = [p for p in await owner_pages(db, user_id, locked=True) if p.parent_id == data.parent_id]
    page = NotePage(id=str(uuid4()), user_id=user_id, parent_id=data.parent_id,
                    title=data.title.strip() or "无标题", body_json=body, body_text=body_text(body),
                    revision=1, schema_version=1, sort_order=len(siblings), is_favorite=False)
    db.add(page)
    await db.flush()
    db.add(NoteRevision(page_id=page.id, revision=1, title=page.title, body_json=body))
    await queue_index(db, page)
    await db.commit()
    return page


async def save_page(db, user_id, page_id, data):
    await lock_workspace(db,user_id)
    page = await owned_page(db, user_id, page_id)
    body = validate_body(data.body_json)
    new_title = data.title.strip() or "无标题"
    result = await db.execute(update(NotePage).where(
        NotePage.id == page_id, NotePage.user_id == user_id, NotePage.revision == data.base_revision,
        NotePage.archived_at.is_(None)
    ).values(title=new_title, body_json=body, body_text=body_text(body),
             revision=data.base_revision + 1, updated_at=datetime.now()).execution_options(synchronize_session=False))
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(409, "页面已在其他窗口更新，本地草稿已保留")
    await db.refresh(page)
    db.add(NoteRevision(page_id=page.id, revision=page.revision, title=page.title, body_json=body))
    await queue_index(db, page)
    await db.commit()
    return page


async def move_page(db, user_id, page_id, data):
    await lock_workspace(db, user_id)
    page = await owned_page(db, user_id, page_id, locked=True)
    pages = await owner_pages(db, user_id, locked=True)
    if data.parent_id:
        await owned_page(db, user_id, data.parent_id, locked=True)
        if data.parent_id in descendants(pages, page_id):
            raise HTTPException(422, "不能将页面移入自身或子页面")
    old_parent = page.parent_id
    page.parent_id = data.parent_id
    siblings = [p for p in pages if p.parent_id == data.parent_id and p.id != page_id]
    siblings.insert(min(data.position, len(siblings)), page)
    for index, item in enumerate(siblings):
        item.sort_order = index
    if old_parent != data.parent_id:
        for index, item in enumerate(p for p in pages if p.parent_id == old_parent and p.id != page_id):
            item.sort_order = index
    page.updated_at = datetime.now()
    await bump_revision(db,user_id)
    await db.commit()
    return page


async def archive_page(db, user_id, page_id, restore=False):
    await lock_workspace(db, user_id)
    page = await owned_page(db, user_id, page_id, archived=True, locked=True)
    pages = await owner_pages(db, user_id, archived=True, locked=True)
    if restore:
        if not page.archived_at:
            return page
        group = page.archive_group
        targets = [p for p in pages if p.archive_group == group] if group else [page]
        target_ids = {p.id for p in targets}
        active_ids = {p.id for p in pages if not p.archived_at} | target_ids
        for item in targets:
            if item.parent_id not in active_ids:
                item.parent_id = None
            item.archived_at, item.archive_group = None, None
            await queue_index(db, item)
    else:
        group, stamp = str(uuid4()), datetime.now()
        ids = descendants([p for p in pages if not p.archived_at], page_id)
        for item in pages:
            if item.id in ids and not item.archived_at:
                item.archived_at, item.archive_group = stamp, group
        await bump_revision(db,user_id)
    await db.commit()
    return page


async def resolve_scope(db, user_id, scope):
    if scope is None or scope.type == "files":
        return []
    pages = await owner_pages(db, user_id)
    if scope.type == "all":
        return pages
    if not scope.page_id:
        raise HTTPException(422, "请指定检索页面")
    await owned_page(db, user_id, scope.page_id)
    ids = descendants(pages, scope.page_id) if scope.type == "subtree" else {scope.page_id}
    return [p for p in pages if p.id in ids]
