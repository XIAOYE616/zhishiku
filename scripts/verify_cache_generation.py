"""Real MySQL/Redis/Celery/local retrieval acceptance; no paid model calls."""
import argparse
import asyncio
import json
import secrets
import sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main
import httpx
from sqlalchemy import delete,select,func
from config.database import AsyncSessionLocal,async_engine
from models.user import User
from models.knowledge import KnowledgeDocument,KnowledgeChunk
from models.knowledge_task import KnowledgeTask
from models.note import NotePage,NoteRevision,NoteChunk,NoteIndexState
from services.knowledge_revision import snapshot_revision
from services import cache,hybrid_retriever as hybrid
from services.note_index import note_collection
from utils.jwt import create_access_token

async def run():
    uid=1820000000+secrets.randbelow(1000000);created=False;documents=[];pages=[];events=[];captured=[]
    original_get=hybrid.get_rag_cache
    async def observe(user,question,scope):captured.append(scope);return await original_get(user,question,scope)
    async def revision():
        async with AsyncSessionLocal() as db:return await snapshot_revision(db,uid)
    async def retrieve():
        async with AsyncSessionLocal() as db:return await hybrid.hybrid_search(db,uid,'CZ4901项目的硬件预算是多少',limit=5)
    async def wait_index(client,tid):
        for _ in range(100):
            response=await client.get(f'/api/knowledge/tasks/{tid}');response.raise_for_status();state=response.json()
            if state['status']=='completed':return
            if state['status'] in ('failed','needs_attention'):raise AssertionError(state)
            await asyncio.sleep(.3)
        raise AssertionError('Index timeout')
    async def upload(client,name,text):
        response=await client.post('/api/knowledge/upload',files={'file':(name,text.encode('utf-8'),'text/plain')});response.raise_for_status()
        value=response.json()
        if value['document_id'] not in documents:documents.append(value['document_id'])
        await wait_index(client,value['task_id']);return value['document_id']
    try:
        async with AsyncSessionLocal() as db:
            assert await db.get(User,uid) is None
            base_count=await db.scalar(select(func.count()).select_from(KnowledgeDocument))
            db.add(User(userid=uid,password='disposable-no-login'));await db.commit();created=True
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8002',timeout=30,headers={'Authorization':'Bearer '+create_access_token({'sub':str(uid)})}) as client:
            with patch.object(hybrid,'get_rag_cache',observe):
                first=await upload(client,'cache-a.txt','验收项目CZ4901，硬件预算为300元。')
                old_revision=await revision();old=await retrieve();old_scope=captured[-1]
                assert any(c['document_id']==first for c in old)
                second=await upload(client,'cache-b.txt','验收项目CZ4901补充资料，硬件预算调整为1500元。')
                added_revision=await revision();assert added_revision>old_revision
                # Simulate a request started earlier finishing AFTER all invalidation.
                await cache.set_rag_cache(uid,'CZ4901项目的硬件预算是多少',old,old_scope)
                assert await cache.get_rag_cache(uid,'CZ4901项目的硬件预算是多少',old_scope)==old
                current=await retrieve();assert captured[-1]!=old_scope
                assert any(c['document_id']==second for c in current)
                events.append({'case':'late_old_cache_after_addition','passed':True,'before':old_revision,'after':added_revision})
                previous_ids={c['chunk_id'] for c in current if c['document_id']==first}
                await upload(client,'cache-a.txt','验收项目CZ4901，硬件预算更新为700元。')
                updated_revision=await revision();assert updated_revision>added_revision
                current=await retrieve();assert not previous_ids.intersection(c['chunk_id'] for c in current)
                events.append({'case':'same_file_replaced','passed':True,'after':updated_revision})
                response=await client.post(f'/api/knowledge/documents/{second}/reindex');response.raise_for_status()
                task_id=response.json()['data']['id'];start_revision=await revision();assert start_revision>updated_revision
                await wait_index(client,task_id);ready_revision=await revision();assert ready_revision>start_revision
                events.append({'case':'reindex_start_and_publish','passed':True,'start':start_revision,'published':ready_revision})
                response=await client.delete(f'/api/knowledge/documents/{first}');response.raise_for_status();documents.remove(first)
                deleted_revision=await revision();assert deleted_revision>ready_revision
                assert all(c['document_id']!=first for c in await retrieve())
                events.append({'case':'delete_file','passed':True,'after':deleted_revision})
                body={'type':'doc','content':[{'type':'paragraph','attrs':{'blockId':'cache-test'},'content':[{'type':'text','text':'笔记预算1500元。'}]}]}
                response=await client.post('/api/pages',json={'title':'缓存验收笔记','body_json':body});response.raise_for_status();pid=response.json()['data']['id'];pages.append(pid)
                queued_revision=await revision();assert queued_revision>deleted_revision
                async def wait_note():
                    for _ in range(100):
                        response=await client.get(f'/api/pages/{pid}');response.raise_for_status();item=response.json()['data']
                        if item['index']['status']=='ready':return item
                        if item['index']['status']=='failed':raise AssertionError(item['index'])
                        await asyncio.sleep(.3)
                    raise AssertionError('Note timeout')
                await wait_note();published_revision=await revision();assert published_revision>queued_revision
                response=await client.post(f'/api/pages/{pid}/archive');response.raise_for_status();archived_revision=await revision();assert archived_revision>published_revision
                response=await client.post(f'/api/pages/{pid}/unarchive');response.raise_for_status();assert await revision()>archived_revision
                await wait_note()
                events.append({'case':'note_create_publish_archive_restore','passed':True,'queued':queued_revision,'published':published_revision,'after':await revision()})
                async with AsyncSessionLocal() as db:
                    owned=(await db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.user_id==uid))).all()
                    assert len(owned)==1
    finally:
        if created:
            async with httpx.AsyncClient(base_url='http://127.0.0.1:8002',timeout=20,headers={'Authorization':'Bearer '+create_access_token({'sub':str(uid)})}) as client:
                for did in documents:
                    status=await client.get(f'/api/knowledge/documents/{did}/processing')
                    if status.status_code==200 and status.json()['data'] and status.json()['data']['status'] in ('queued','processing'):
                        await client.post(f"/api/knowledge/tasks/{status.json()['data']['id']}/cancel")
                    response=await client.delete(f'/api/knowledge/documents/{did}');response.raise_for_status()
            if pages:
                await asyncio.to_thread(note_collection().delete,where={'user_id':uid})
            async with AsyncSessionLocal() as db:
                await db.execute(delete(NoteChunk).where(NoteChunk.page_id.in_(pages)))
                await db.execute(delete(NoteRevision).where(NoteRevision.page_id.in_(pages)))
                await db.execute(delete(NoteIndexState).where(NoteIndexState.page_id.in_(pages)))
                await db.execute(delete(NotePage).where(NotePage.user_id==uid))
                await db.execute(delete(KnowledgeTask).where(KnowledgeTask.user_id==uid))
                await db.execute(delete(User).where(User.userid==uid));await db.commit()
                assert await db.scalar(select(func.count()).select_from(KnowledgeDocument))==base_count
            await cache.invalidate_user_rag_cache(uid)
        await cache.close_cache_client();await async_engine.dispose()
    report={'mysql_redis_celery':'real_local','retrieval_models':'real_local','cloud_calls':0,'temporary_data_removed':True,'events':events}
    Path('logs/cache-epoch-live-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',action='store_true');args=p.parse_args()
    if not args.run:p.error('Use --run to create and clean temporary local test data.')
    asyncio.run(run())
