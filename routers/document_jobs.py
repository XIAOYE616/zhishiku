import json
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Literal
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from config.database import get_db
from dependencies.auth import get_current_user
from models.user import User
from models.document_job import DocumentJob
from models.knowledge_task import KnowledgeTask
from models.knowledge import KnowledgeDocument
from services.document_jobs import snapshot,source_signature,summary_limits,batches,parts_for,model_signature,has_journal

router=APIRouter(prefix='/api/document-jobs',tags=['document jobs'])

class JobCreate(BaseModel):
    document_id:int
    kind:Literal['graph','summary']
    confirmed:bool=False

class Retry(BaseModel):
    acknowledge_unknown:bool=False

def response(job,current_signature=None):
    result=json.loads(job.result_json) if job.result_json else None
    try:
        checkpoint=json.loads(job.checkpoint_json or '{}')
        if not isinstance(checkpoint,dict):raise ValueError('invalid checkpoint')
    except (ValueError,TypeError):checkpoint={}
    return {'id':job.id,'document_id':job.document_id,'kind':job.kind,'status':job.status,'stage':job.stage,
            'progress':job.progress,'error_message':job.error_message,'result':result,
            'requires_confirmation':bool(checkpoint.get('remote_pending') and not has_journal(job.id,checkpoint)),
            'source_current':(result.get('source_signature')==current_signature if result and current_signature else None)}

async def checked_snapshot(db,user_id,document_id):
    latest=await db.scalar(select(KnowledgeTask).where(KnowledgeTask.document_id==document_id,KnowledgeTask.user_id==user_id).order_by(KnowledgeTask.id.desc()).limit(1))
    if latest and latest.status!='completed': raise HTTPException(409,'请先完成资料索引后再进行此操作')
    try:return await snapshot(db,user_id,document_id)
    except ValueError as error:raise HTTPException(404,str(error)) from error

@router.get('/estimate/{document_id}')
async def estimate(document_id:int,kind:Literal['graph','summary']='summary',user:User=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    document,chunks=await checked_snapshot(db,user.userid,document_id)
    try:leaf_calls=len(chunks) if kind=='graph' else len(list(batches(parts_for(chunks),summary_limits()[0])))
    except ValueError as error:raise HTTPException(422,str(error)) from error
    return {'document_id':document_id,'filename':document.filename,'kind':kind,'source_chunks':len(chunks),
            'initial_calls':leaf_calls,'notice':'将调用云端模型并消耗Token；总结还可能进行多级合并，实际调用数及费用以执行为准'}

@router.post('')
async def create(payload:JobCreate,user:User=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    if not payload.confirmed: raise HTTPException(400,'请先查看任务规模并确认云端调用')
    await db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.id==payload.document_id,KnowledgeDocument.user_id==user.userid).with_for_update())
    _,chunks=await checked_snapshot(db,user.userid,payload.document_id)
    active=await db.scalar(select(DocumentJob).where(DocumentJob.user_id==user.userid,DocumentJob.document_id==payload.document_id,
        DocumentJob.kind==payload.kind,DocumentJob.status.in_(['queued','processing','needs_attention'])).order_by(DocumentJob.id.desc()).limit(1))
    if active:return {'data':response(active),'existing':True}
    job=DocumentJob(user_id=user.userid,document_id=payload.document_id,kind=payload.kind,
                    checkpoint_json=json.dumps({'source_signature':source_signature(chunks),'model_signature':model_signature()}))
    db.add(job);await db.commit();await db.refresh(job)
    return {'data':response(job)}

@router.get('')
async def listing(document_id:int,user:User=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    rows=(await db.scalars(select(DocumentJob).where(DocumentJob.user_id==user.userid,DocumentJob.document_id==document_id).order_by(DocumentJob.id.desc()).limit(20))).all()
    signature=None
    if rows:
        try:_,chunks=await snapshot(db,user.userid,document_id);signature=source_signature(chunks)
        except ValueError:signature='unavailable'
    return {'data':[response(row,signature) for row in rows]}

@router.get('/{job_id}')
async def read(job_id:int,user:User=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    job=await db.scalar(select(DocumentJob).where(DocumentJob.id==job_id,DocumentJob.user_id==user.userid))
    if not job:raise HTTPException(404,'任务不存在或无权访问')
    signature=None
    if job.result_json:
        try:_,chunks=await snapshot(db,user.userid,job.document_id);signature=source_signature(chunks)
        except ValueError:signature='unavailable'
    return {'data':response(job,signature)}

@router.post('/{job_id}/cancel')
async def cancel(job_id:int,user:User=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    job=await db.scalar(select(DocumentJob).where(DocumentJob.id==job_id,DocumentJob.user_id==user.userid).with_for_update())
    if not job:raise HTTPException(404,'任务不存在或无权访问')
    if job.status in ['queued','processing']:
        job.status,job.lease_token,job.error_message='cancelled',None,'已停止后续调用；已发出的云端请求可能仍会计费'
        await db.commit()
    return {'data':response(job)}

@router.post('/{job_id}/retry')
async def retry(job_id:int,payload:Retry,user:User=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    job=await db.scalar(select(DocumentJob).where(DocumentJob.id==job_id,DocumentJob.user_id==user.userid).with_for_update())
    if not job:raise HTTPException(404,'任务不存在或无权访问')
    if job.status not in ['failed','cancelled','needs_attention']:raise HTTPException(409,'当前任务无需重试')
    _,chunks=await checked_snapshot(db,user.userid,job.document_id)
    try:
        cp=json.loads(job.checkpoint_json or '{}')
        if not isinstance(cp,dict):raise ValueError('invalid checkpoint')
    except (ValueError,TypeError):raise HTTPException(409,'任务检查点损坏，请重新创建任务；原资料保留')
    if cp.get('source_signature')!=source_signature(chunks):raise HTTPException(409,'资料版本已变化，请新建任务')
    if has_journal(job.id,cp):cp['remote_pending']=False
    if cp.get('remote_pending') and not payload.acknowledge_unknown:raise HTTPException(409,'上次调用结果未知，请先核对费用并明确确认重试')
    if payload.acknowledge_unknown:cp['remote_pending']=False
    job.status,job.dispatched_at,job.lease_token,job.attempts='queued',None,None,0
    job.checkpoint_json=json.dumps(cp);await db.commit()
    return {'data':response(job)}
