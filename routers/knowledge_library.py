"""知识库集合与标签接口:给桌面端和手机端的「归类」用。"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from config.database import get_db
from crud import knowledge_library as library
from dependencies.auth import get_current_user
from models.user import User

router = APIRouter(prefix="/api/knowledge", tags=["knowledge-library"])


class CollectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class CollectionAssign(BaseModel):
    collection_id: int | None = None


class TagsUpdate(BaseModel):
    tags: list[str] = Field(default_factory=list, max_length=12)


def _map_error(error: Exception) -> HTTPException:
    if isinstance(error, LookupError):
        return HTTPException(status_code=404, detail=str(error))
    if isinstance(error, ValueError):
        return HTTPException(status_code=400, detail=str(error))
    return HTTPException(status_code=500, detail="操作失败")


@router.get("/collections")
async def list_collections(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return {"data": await library.list_collections(db, current_user.userid)}


@router.post("/collections")
async def create_collection(
    payload: CollectionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        collection = await library.create_collection(db, current_user.userid, payload.name)
        await db.commit()
    except (ValueError, LookupError) as error:
        raise _map_error(error) from error
    return {"id": collection.id, "name": collection.name, "document_count": 0}


@router.patch("/collections/{collection_id}")
async def rename_collection(
    collection_id: int,
    payload: CollectionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        collection = await library.rename_collection(
            db, current_user.userid, collection_id, payload.name
        )
        await db.commit()
    except (ValueError, LookupError) as error:
        raise _map_error(error) from error
    return {"id": collection.id, "name": collection.name}


@router.delete("/collections/{collection_id}")
async def delete_collection(
    collection_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        await library.delete_collection(db, current_user.userid, collection_id)
        await db.commit()
    except (ValueError, LookupError) as error:
        raise _map_error(error) from error
    return {"message": "集合已删除,里面的资料变为未分类", "collection_id": collection_id}


@router.put("/documents/{document_id}/collection")
async def assign_collection(
    document_id: int,
    payload: CollectionAssign,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        await library.set_document_collection(
            db, current_user.userid, document_id, payload.collection_id
        )
        await db.commit()
    except (ValueError, LookupError) as error:
        raise _map_error(error) from error
    return {"document_id": document_id, "collection_id": payload.collection_id}


@router.put("/documents/{document_id}/tags")
async def update_tags(
    document_id: int,
    payload: TagsUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        tags = await library.set_document_tags(
            db, current_user.userid, document_id, payload.tags
        )
        await db.commit()
    except (ValueError, LookupError) as error:
        raise _map_error(error) from error
    return {"document_id": document_id, "tags": tags}
