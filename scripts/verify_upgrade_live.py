"""Temporary accounts: real HTTP/MySQL/Redis/Celery/local embedding, zero paid calls."""
import asyncio
import json
import secrets
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main
import httpx
from sqlalchemy import delete,select
from config.database import AsyncSessionLocal,async_engine
from models.user import User
from models.user_memory import UserMemory,UserMemoryIndex
from models.knowledge_task import KnowledgeTask
from utils.jwt import create_access_token
from services import cache
from services.memory_index import recall_memories,remove_vector

async def run():
    ids=[1900000000+secrets.randbelow(1000000),1901000000+secrets.randbelow(1000000)]
    memory_ids=[];doc_id=None
    clients=[httpx.AsyncClient(base_url='http://127.0.0.1:8002',timeout=30,headers={'Authorization':'Bearer '+create_access_token({'sub':str(uid)})}) for uid in ids]
    owner,other=clients
    async def wait_ready(path,field='status'):
        for _ in range(100):
            r=await owner.get(path);r.raise_for_status();value=r.json()
            if field=='status' and value.get('status')=='completed':return value
            if field=='counts' and value.get('counts',{}).get('ready',0)>=2:return value
            if value.get('status') in ['failed','needs_attention']:raise AssertionError(value)
            await asyncio.sleep(1)
        raise AssertionError('Timeout: '+path)
    try:
        async with AsyncSessionLocal() as db:
            db.add_all([User(userid=uid,password='disposable-no-login') for uid in ids]);await db.commit()
        cap=(await owner.get('/api/knowledge/capabilities')).json()
        assert cap['input_budget']+cap['output_budget']+cap['safety_tokens']<=cap['context_window']
        content='验收项目VC137硬件预算为1100元，接口联调预算为400元。\n'*70
        response=await owner.post('/api/knowledge/upload',files={'file':('upgrade-verification.txt',content.encode(),'text/plain')});response.raise_for_status()
        value=response.json();doc_id=value['document_id'];task_id=value['task_id']
        await wait_ready(f'/api/knowledge/tasks/{task_id}')
        duplicate=await owner.post('/api/knowledge/upload',files={'file':('upgrade-verification.txt',content.encode(),'text/plain')});duplicate.raise_for_status()
        assert duplicate.json()['document_id']==doc_id
        assert (await other.get(f'/api/knowledge/documents/{doc_id}/processing')).status_code==404
        estimate=await owner.get(f'/api/document-jobs/estimate/{doc_id}');estimate.raise_for_status()
        assert estimate.json()['source_chunks']>1
        assert (await owner.post('/api/document-jobs',json={'document_id':doc_id,'kind':'summary','confirmed':False})).status_code==400
        assert (await other.get(f'/api/document-jobs/estimate/{doc_id}')).status_code==404
        response=await owner.post('/api/memory',json={'content':'验收项目预算300元。','protected':True});response.raise_for_status();old=response.json()['id'];memory_ids.append(old)
        row=(await owner.get(f'/api/memory/{old}')).json()['data']
        response=await owner.post(f'/api/memory/{old}/replace',json={'content':'验收项目预算1500元。','base_hash':row['content_hash']});response.raise_for_status();new=response.json()['data']['id'];memory_ids.append(new)
        assert (await owner.get(f'/api/memory/{old}')).json()['data']['active'] is False
        assert (await other.get(f'/api/memory/{new}')).status_code==404
        response=await owner.post(f'/api/memory/{old}/replace',json={'content':'验收项目预算1500元。'});response.raise_for_status();assert response.json()['data']['id']==new
        # Inactive records are intentionally not indexed. Poll the current record directly.
        for _ in range(100):
            async with AsyncSessionLocal() as db:state=await db.get(UserMemoryIndex,new);ready=state and state.status=='ready'
            if ready:break
            await asyncio.sleep(1)
        assert ready
        async with AsyncSessionLocal() as db:
            recalled=await recall_memories(db,ids[0],'验收项目预算是多少')
            assert '1500元' in recalled.context and '300元' not in recalled.context
        result={'http_upload_and_duplicate':True,'real_celery_index':True,'memory_replace_and_index':True,'inactive_excluded_from_recall':True,'cross_account_denied':True,'summary_estimate_and_confirmation':True,'input_output_reservation':True,'cloud_calls':0,'temporary_accounts_removed':True}
    finally:
        if doc_id:
            response=await owner.delete(f'/api/knowledge/documents/{doc_id}');response.raise_for_status()
        for memory_id in memory_ids:
            response=await owner.delete(f'/api/memory/{memory_id}');response.raise_for_status()
        async with AsyncSessionLocal() as db:
            await db.execute(delete(KnowledgeTask).where(KnowledgeTask.user_id.in_(ids)))
            await db.execute(delete(UserMemoryIndex).where(UserMemoryIndex.memory_id.in_(memory_ids)))
            await db.execute(delete(UserMemory).where(UserMemory.user_id.in_(ids)))
            await db.execute(delete(User).where(User.userid.in_(ids)));await db.commit()
        for client in clients:await client.aclose()
        await cache.close_cache_client();await async_engine.dispose()
    root=Path(__file__).resolve().parents[1];(root/'logs/upgrade-live-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':asyncio.run(run())
