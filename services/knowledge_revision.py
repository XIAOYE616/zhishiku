"""Per-owner retrieval generation, committed atomically with knowledge mutations."""
from sqlalchemy import select,update
from models.user import User


async def lock_owner(db,user_id):
    # Lock order: owner -> page/document -> index state/task.
    value=await db.scalar(select(User.userid).where(User.userid==user_id).with_for_update())
    if value is None:raise LookupError('Knowledge owner does not exist')


async def bump_revision(db,user_id):
    """No commit here: rollback must roll back both data and generation."""
    result=await db.execute(update(User).where(User.userid==user_id).values(
        rag_revision=User.rag_revision+1).execution_options(synchronize_session=False))
    if result.rowcount!=1:raise LookupError('Knowledge owner does not exist')


async def snapshot_revision(db,user_id):
    # Read the same SQL snapshot as the chunks. Never reread a newer generation
    # at write-back and accidentally attach it to older retrieval results.
    value=await db.scalar(select(User.rag_revision).where(User.userid==user_id))
    if value is None:raise LookupError('Knowledge owner does not exist')
    return int(value)
