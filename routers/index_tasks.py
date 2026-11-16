from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from config.database import get_db
from dependencies.auth import get_current_user
from models.user import User
from models.knowledge import KnowledgeDocument
from models.knowledge_task import KnowledgeTask
from crud.knowledge_task import create_task
from services.knowledge_revision import lock_owner,bump_revision

router=APIRouter(prefix='/api/knowledge',tags=['knowledge task controls'])

@router.get('/capabilities')
async def capabilities(user:User=Depends(get_current_user)):
    from routers.knowledge import MAX_UPLOAD_SIZE,AUDIO_MAX_UPLOAD_SIZE
    from services.document_structure import MAX_PDF_PAGES,MAX_TOTAL_PDF_PAGES
    from services.model_budget import CONTEXT_WINDOW,INPUT_BUDGET,OUTPUT_BUDGET,SAFETY_TOKENS
    return {'max_upload_bytes':MAX_UPLOAD_SIZE,'audio_max_upload_bytes':AUDIO_MAX_UPLOAD_SIZE,
            'ocr_max_pages':MAX_PDF_PAGES,'pdf_max_pages':MAX_TOTAL_PDF_PAGES,
            'context_window':CONTEXT_WINDOW,'input_budget':INPUT_BUDGET,'output_budget':OUTPUT_BUDGET,'safety_tokens':SAFETY_TOKENS}

def data(task):
    return {'id':task.id,'task_id':task.id,'kind':'index','document_id':task.document_id,'status':task.status,
            'stage':task.stage,'progress':task.progress,'attempts':task.attempts,'error_message':task.error_message}

@router.get('/documents/{document_id}/processing')
async def processing(document_id:int,user:User=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    doc=await db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.id==document_id,KnowledgeDocument.user_id==user.userid))
    if not doc:raise HTTPException(404,'资料不存在或无权访问')
    task=await db.scalar(select(KnowledgeTask).where(KnowledgeTask.document_id==document_id,KnowledgeTask.user_id==user.userid).order_by(KnowledgeTask.id.desc()).limit(1))
    return {'data':data(task) if task else None}

@router.post('/documents/{document_id}/reindex')
async def reindex(document_id:int,user:User=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    await lock_owner(db,user.userid)
    doc=await db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.id==document_id,KnowledgeDocument.user_id==user.userid).with_for_update())
    if not doc:raise HTTPException(404,'资料不存在或无权访问')
    active=await db.scalar(select(KnowledgeTask).where(KnowledgeTask.document_id==document_id,KnowledgeTask.status.in_(['queued','processing'])).limit(1))
    if active:return {'data':data(active),'existing':True}
    task=await create_task(db,user.userid,document_id)
    return {'data':data(task)}

@router.post('/tasks/{task_id}/cancel')
async def cancel(task_id:int,user:User=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    await lock_owner(db,user.userid)
    task=await db.scalar(select(KnowledgeTask).where(KnowledgeTask.id==task_id,KnowledgeTask.user_id==user.userid).with_for_update())
    if not task:raise HTTPException(404,'任务不存在或无权访问')
    if task.status in ['queued','processing']:
        task.status,task.lease_token,task.error_message='cancelled',None,'已取消，原文件和阶段检查点已保留'
        await bump_revision(db,user.userid)
        await db.commit()
    return {'data':data(task)}

@router.post('/tasks/{task_id}/retry')
async def retry(task_id:int,user:User=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    await lock_owner(db,user.userid)
    task=await db.scalar(select(KnowledgeTask).where(KnowledgeTask.id==task_id,KnowledgeTask.user_id==user.userid).with_for_update())
    if not task:raise HTTPException(404,'任务不存在或无权访问')
    newest=await db.scalar(select(KnowledgeTask.id).where(KnowledgeTask.document_id==task.document_id).order_by(KnowledgeTask.id.desc()).limit(1))
    if newest!=task.id:raise HTTPException(409,'已有更新的处理任务，请查看最新状态')
    if task.status not in ['failed','cancelled','needs_attention']:raise HTTPException(409,'当前任务无需重试')
    task.status,task.stage,task.lease_token,task.dispatched_at,task.attempts='queued','queued',None,None,0
    task.error_message=None
    await bump_revision(db,user.userid)
    await db.commit()
    return {'data':data(task)}
