"""Upgrade invariants: local SQLite and mocked paid calls, never production writes."""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from fastapi import FastAPI, HTTPException
import httpx
import main  # register metadata, without running lifespan
from models.user import Base, User
from models.knowledge import KnowledgeDocument, KnowledgeChunk
from models.knowledge_task import KnowledgeTask
from models.document_job import DocumentJob
from models.user_memory import UserMemory
from services import task_runtime as runtime, document_jobs as jobs, knowledge_processor as processor
from services.document_structure import Block, PARAGRAPH, blocks_from_pdf
from services.chunking import chunk_blocks, canonical_text
from services.embedding_tokens import token_count, TOKEN_LIMIT
from services.hybrid_retriever import merge_with_rrf, query_identifiers, identifier_matches
from services import user_memory
from config.database import get_db
from dependencies.auth import get_current_user


class PureUpgrade(unittest.TestCase):
    def test_heading_only_document_is_not_lost(self):
        from services.document_structure import blocks_from_text
        self.assertIn('项目预算1500元',chunk_blocks(blocks_from_text('项目预算1500元'))[0].text)
    def test_worker_reuses_live_event_loop_for_multiple_tasks(self):
        from worker.tasks import run_async_task
        async def identity():return asyncio.get_running_loop()
        first=run_async_task(identity);second=run_async_task(identity)
        self.assertIs(first,second);self.assertFalse(first.is_closed())

    def test_token_boundaries_and_exact_source_ranges(self):
        for body in ['中文资料和精确数字1500元。'*180, 'def f():\n    return "A-123"\n'*130, 'A detailed evidence sentence. '*180]:
            with self.subTest(body=body[:15]):
                blocks=[Block(PARAGRAPH, body)]
                chunks=chunk_blocks(blocks,doc_title='很长的资料标题'*90)
                source=canonical_text(blocks)
                self.assertGreater(len(chunks),1)
                covered=set()
                for c in chunks:
                    self.assertLessEqual(token_count(c.embed_text),TOKEN_LIMIT)
                    self.assertEqual(source[c.char_start:c.char_end],c.text)
                    covered.update(range(c.char_start,c.char_end))
                self.assertTrue(all(i in covered for i,x in enumerate(source) if not x.isspace()))

    def test_note_splits_full_body_without_truncation(self):
        from services.note_index import make_chunks
        body={'type':'doc','content':[{'type':'paragraph','attrs':{'blockId':'b1'},'content':[{'type':'text','text':'完整笔记。'*400}]}]}
        chunks=make_chunks('page',1,'标题',body)
        self.assertGreater(len(chunks),2)
        self.assertTrue(all(token_count(c['embedding_text'])<=TOKEN_LIMIT for c in chunks))
        self.assertEqual({c['block_id'] for c in chunks},{'b1'})

    def test_rrf_same_channel_duplicates_do_not_inflate_score(self):
        a,b={'chunk_id':1},{'chunk_id':2}
        self.assertEqual(merge_with_rrf([a,b],[b,a]),merge_with_rrf([a,b],[b,a,a,a,a]))
        mixed=merge_with_rrf([a],[{'chunk_id':1,'source_type':'page'}])
        self.assertEqual(len(mixed),2)

    def test_identifier_boundaries(self):
        identifiers=query_identifiers('项目PX001硬件预算和Qwen3版本')
        self.assertIn('PX001',identifiers)
        self.assertEqual(identifier_matches({'content':'PX0012'},['PX001']),0)
        self.assertEqual(identifier_matches({'content':'项目px001预算'},['PX001']),1)

    def test_local_and_cloud_budgets_reserve_output(self):
        for provider,window in [('ollama',8192),('deepseek',32768)]:
            env=dict(os.environ,LLM_PROVIDER=provider,LOCAL_LLM_NUM_CTX='8192',CHAT_CONTEXT_WINDOW='32768',CHAT_INPUT_BUDGET='24000',CHAT_HISTORY_THRESHOLD='12000')
            result=subprocess.check_output([sys.executable,'-c','import json; from services.model_budget import *; from services.context_compressor import HISTORY_THRESHOLD; print(json.dumps([CONTEXT_WINDOW,INPUT_BUDGET,OUTPUT_BUDGET,SAFETY_TOKENS,HISTORY_THRESHOLD]))'],env=env,text=True)
            w,i,o,s,t=json.loads(result.strip().splitlines()[-1])
            self.assertEqual(w,window);self.assertLessEqual(i+o+s,w);self.assertLess(t,i)

    def test_mixed_pdf_ocr_cache_and_blank_pages(self):
        import fitz
        from PIL import Image
        import io
        image=io.BytesIO();Image.new('RGB',(20,20),'red').save(image,format='PNG')
        pdf=fitz.open();pdf.new_page().insert_text((50,50),'Readable page text.')
        pdf.new_page();pdf.new_page().insert_image(fitz.Rect(10,10,100,100),stream=image.getvalue())
        content=pdf.tobytes();pdf.close()
        with tempfile.TemporaryDirectory() as directory, patch('services.ocr.extract_text_from_image',Mock(return_value='扫描资料正文。')) as ocr:
            blocks=blocks_from_pdf(content,directory)
            self.assertEqual({b.page_no for b in blocks},{1,3});ocr.assert_called_once()
            self.assertEqual(blocks,blocks_from_pdf(content,directory));ocr.assert_called_once()
        with patch('services.document_structure.MAX_TOTAL_PDF_PAGES',2):
            with self.assertRaisesRegex(ValueError,'最多支持2页'):blocks_from_pdf(content)
        with patch('services.ocr.extract_text_from_image',Mock(side_effect=RuntimeError('OCR down'))):
            with self.assertRaisesRegex(ValueError,'第3页处理失败'):blocks_from_pdf(content)

    def test_repeatable_legacy_migration(self):
        from sqlalchemy import create_engine, inspect
        from services.upgrade_migration import migrate_upgrade
        engine=create_engine('sqlite:///:memory:')
        with engine.begin() as db:
            db.execute(text('CREATE TABLE knowledge_task (id INTEGER PRIMARY KEY)'))
            db.execute(text('CREATE TABLE user_memory (id INTEGER PRIMARY KEY)'))
            migrate_upgrade(db);migrate_upgrade(db)
            self.assertIn('lease_token',{c['name'] for c in inspect(db).get_columns('knowledge_task')})
            self.assertIn('active',{c['name'] for c in inspect(db).get_columns('user_memory')})
        engine.dispose()


class AsyncUpgrade(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.engine=create_async_engine('sqlite+aiosqlite:///'+str(self.root/'db.sqlite'))
        async with self.engine.begin() as c:await c.run_sync(Base.metadata.create_all)
        self.sessions=async_sessionmaker(self.engine,expire_on_commit=False)
        self.source=self.root/'input.txt';self.source.write_text('原资料。'*100,encoding='utf-8')
        async with self.sessions() as db:
            db.add_all([User(userid=1,password='test'),User(userid=2,password='test')]);await db.flush()
            doc=KnowledgeDocument(user_id=1,filename='测试.txt',file_path=str(self.source),file_type='txt')
            db.add(doc);await db.commit();self.doc=doc.id

    async def asyncTearDown(self):
        await self.engine.dispose();self.temp.cleanup()

    async def index_task(self,**kwargs):
        async with self.sessions() as db:
            row=KnowledgeTask(user_id=1,document_id=self.doc,**kwargs);db.add(row);await db.commit();return row.id

    async def action(self,kind='summary',count=10):
        async with self.sessions() as db:
            chunks=[KnowledgeChunk(document_id=self.doc,chunk_index=i,content=f'证据{i}。'+'中文材料。'*80,page_no=i+1) for i in range(count)]
            db.add_all(chunks);await db.flush()
            job=DocumentJob(user_id=1,document_id=self.doc,kind=kind,checkpoint_json=json.dumps({'source_signature':jobs.source_signature(chunks)}))
            db.add(job);await db.commit();return job.id

    async def test_claim_and_cancel_revoke_old_lease_even_cached_identity(self):
        task_id=await self.index_task()
        lease=await runtime.claim(KnowledgeTask,task_id,self.sessions)
        self.assertIsNone(await runtime.claim(KnowledgeTask,task_id,self.sessions))
        async with self.sessions() as stale:
            await lease.lock(stale);await stale.commit()
            async with self.sessions() as db:
                row=await db.get(KnowledgeTask,task_id);row.status='cancelled';row.lease_token=None;await db.commit()
            with self.assertRaises(runtime.LeaseLost):await lease.lock(stale)
        with self.assertRaises(runtime.LeaseLost):await lease.progress('completed',100,status='completed')

    async def test_recovery_and_queue_outage_preserve_intent(self):
        from worker.tasks import process_knowledge_task
        task_id=await self.index_task(status='processing',heartbeat_at=datetime.now()-timedelta(minutes=5),attempts=1,lease_token='old')
        with patch.object(runtime,'AsyncSessionLocal',self.sessions),patch.object(process_knowledge_task,'apply_async',Mock(side_effect=RuntimeError('offline'))) as send:
            await runtime.recover_and_dispatch();await runtime.recover_and_dispatch()
        self.assertEqual(send.call_count,1)
        async with self.sessions() as db:
            row=await db.get(KnowledgeTask,task_id);self.assertEqual(row.status,'queued');self.assertIsNone(row.lease_token)

    async def test_unknown_paid_call_stops_but_known_journal_can_resume(self):
        from worker.tasks import process_document_job
        ids=[]
        for known in [False,True]:
            job_id=await self.action(count=1);ids.append(job_id)
            async with self.sessions() as db:
                row=await db.get(DocumentJob,job_id);cp=json.loads(row.checkpoint_json);cp.update(remote_pending=True,pending_key='summary-0-0')
                row.checkpoint_json=json.dumps(cp);row.status='processing';row.heartbeat_at=datetime.now()-timedelta(minutes=5);row.attempts=1;await db.commit()
            if known:
                directory=self.root/str(job_id);directory.mkdir();(directory/'summary-0-0.json').write_text('"known result"',encoding='utf-8')
        with patch.object(runtime,'AsyncSessionLocal',self.sessions),patch.object(jobs,'ROOT',self.root),patch.object(process_document_job,'apply_async',Mock()) as send:
            await runtime.recover_and_dispatch()
        self.assertEqual(send.call_count,1)
        async with self.sessions() as db:
            self.assertEqual((await db.get(DocumentJob,ids[0])).status,'needs_attention')
            self.assertEqual((await db.get(DocumentJob,ids[1])).status,'queued')

    async def test_exhausted_and_corrupt_checkpoint_become_actionable(self):
        ids=[await self.index_task(status='processing',heartbeat_at=datetime.now()-timedelta(minutes=5),attempts=3),await self.index_task(checkpoint_json='invalid')]
        with patch.object(runtime,'AsyncSessionLocal',self.sessions):await runtime.recover_and_dispatch()
        async with self.sessions() as db:
            for task_id in ids:
                row=await db.get(KnowledgeTask,task_id);self.assertEqual(row.status,'failed');self.assertTrue(row.error_message)
        from routers import document_jobs
        job_id=await self.action(count=1)
        async with self.sessions() as db:
            job=await db.get(DocumentJob,job_id);job.checkpoint_json='[]';job.status='failed';await db.commit()
            self.assertEqual(document_jobs.response(job)['status'],'failed')
            with self.assertRaises(HTTPException) as error:await document_jobs.retry(job_id,document_jobs.Retry(),User(userid=1,password='test'),db)
            self.assertEqual(error.exception.status_code,409)

    async def test_index_resume_preserves_chunk_ids_and_skips_completed_batch(self):
        task_id=await self.index_task();body='正文数据。'*5000
        parser=AsyncMock(return_value=[Block(PARAGRAPH,body)])
        calls=[]
        def embedding(batch):
            calls.append(len(batch))
            if len(calls)==2:raise RuntimeError('simulated interruption')
            return [[0.0]*512 for _ in batch]
        with patch.object(processor,'AsyncSessionLocal',self.sessions),patch.object(processor,'CHECKPOINT_ROOT',self.root/'checkpoints'),patch.object(processor,'extract_document_blocks',parser),patch.object(processor,'embed_texts',Mock(side_effect=embedding)),patch.object(processor,'add_chunks',Mock()),patch.object(processor,'delete_document_vectors',Mock()),patch.object(processor,'invalidate_user_rag_cache',AsyncMock()),patch.object(processor,'extract_graph_from_chunk',AsyncMock()) as graph:
            self.assertEqual((await processor.process_knowledge_document(task_id))['status'],'failed')
            async with self.sessions() as db:
                row=await db.get(KnowledgeTask,task_id);self.assertEqual(json.loads(row.checkpoint_json)['embedded'],32)
                before=list(await db.scalars(select(KnowledgeChunk.id).order_by(KnowledgeChunk.chunk_index)))
                row.status='queued';await db.commit()
            self.assertEqual((await processor.process_knowledge_document(task_id))['status'],'completed')
            parser.assert_awaited_once();graph.assert_not_awaited()
            async with self.sessions() as db:self.assertEqual(before,list(await db.scalars(select(KnowledgeChunk.id).order_by(KnowledgeChunk.chunk_index))))
            self.assertEqual(sum(calls)-calls[1],len(before)) # failed second batch is excluded

    async def test_hierarchical_summary_covers_sources_and_reuses_journal(self):
        job_id=await self.action(count=12)
        llm=AsyncMock(return_value='合并资料结论，保留来源#1。')
        with patch.object(jobs,'AsyncSessionLocal',self.sessions),patch.object(jobs,'ROOT',self.root/'journal'),patch.object(jobs,'summary_limits',return_value=(1000,300)),patch('services.llm.ask_llm',llm),patch('services.cache.invalidate_user_rag_cache',AsyncMock()):
            self.assertEqual(await jobs.process_document_job(job_id),'completed');calls=llm.await_count
            self.assertGreater(calls,2)
            async with self.sessions() as db:
                row=await db.get(DocumentJob,job_id);result=json.loads(row.result_json)
                self.assertEqual(result['covered_chunks'],12);self.assertGreaterEqual(result['levels'],2)
                row.status='queued';await db.commit()
            self.assertEqual(await jobs.process_document_job(job_id),'completed');self.assertEqual(llm.await_count,calls)

    async def test_cloud_timeout_not_automatically_resent(self):
        job_id=await self.action(count=1);llm=AsyncMock(side_effect=TimeoutError('result unknown'))
        with patch.object(jobs,'AsyncSessionLocal',self.sessions),patch.object(jobs,'ROOT',self.root/'journal'),patch('services.llm.ask_llm',llm):
            self.assertEqual(await jobs.process_document_job(job_id),'needs_attention')
            async with self.sessions() as db:
                row=await db.get(DocumentJob,job_id);row.status='queued';await db.commit()
            self.assertEqual(await jobs.process_document_job(job_id),'needs_attention');llm.assert_awaited_once()

    async def test_source_changed_before_publish_fails(self):
        job_id=await self.action(count=1)
        async with self.sessions() as db:
            row=await db.scalar(select(KnowledgeChunk));row.content='新版正文';await db.commit()
        with patch.object(jobs,'AsyncSessionLocal',self.sessions),patch('services.llm.ask_llm',AsyncMock()) as llm:
            self.assertEqual(await jobs.process_document_job(job_id),'failed');llm.assert_not_awaited()

    async def test_explicit_graph_task_publishes_and_is_idempotent(self):
        job_id=await self.action(kind='graph',count=2)
        graph=AsyncMock(return_value={'entities':[{'name':'FastAPI','entity_type':'技术','description':'后端框架'}],'relations':[]})
        with patch.object(jobs,'AsyncSessionLocal',self.sessions),patch.object(jobs,'ROOT',self.root/'journal'),patch('services.graph_extractor.extract_graph_from_chunk',graph),patch('services.cache.invalidate_user_rag_cache',AsyncMock()):
            self.assertEqual(await jobs.process_document_job(job_id),'completed')
            self.assertEqual(await jobs.process_document_job(job_id),'already_claimed')
            self.assertEqual(graph.await_count,2)
            self.assertTrue(all(c.kwargs.get('strict') for c in graph.await_args_list))
        async with self.sessions() as db:
            self.assertEqual(json.loads((await db.get(DocumentJob,job_id)).result_json)['source_chunks'],2)

    async def test_invalid_graph_response_is_known_failure_not_silent_empty_success(self):
        from services.graph_extractor import GraphOutputError
        job_id=await self.action(kind='graph',count=1)
        with patch.object(jobs,'AsyncSessionLocal',self.sessions),patch.object(jobs,'ROOT',self.root/'journal'),patch('services.graph_extractor.extract_graph_from_chunk',AsyncMock(side_effect=GraphOutputError('图谱模型返回无效JSON'))):
            self.assertEqual(await jobs.process_document_job(job_id),'failed')
        async with self.sessions() as db:
            row=await db.get(DocumentJob,job_id);self.assertFalse(json.loads(row.checkpoint_json)['remote_pending'])

    async def test_model_change_does_not_mix_cached_results(self):
        job_id=await self.action(count=1)
        async with self.sessions() as db:
            row=await db.get(DocumentJob,job_id);cp=json.loads(row.checkpoint_json);cp['model_signature']='different-model';row.checkpoint_json=json.dumps(cp);await db.commit()
        with patch.object(jobs,'AsyncSessionLocal',self.sessions),patch('services.llm.ask_llm',AsyncMock()) as llm:
            self.assertEqual(await jobs.process_document_job(job_id),'failed');llm.assert_not_awaited()

    async def test_unknown_retry_requires_acknowledgement(self):
        from routers import document_jobs
        job_id=await self.action(count=1)
        async with self.sessions() as db:
            row=await db.get(DocumentJob,job_id);cp=json.loads(row.checkpoint_json);cp.update(remote_pending=True,pending_key='summary-0-0')
            row.status='needs_attention';row.checkpoint_json=json.dumps(cp);await db.commit()
            with self.assertRaises(HTTPException) as error:await document_jobs.retry(job_id,document_jobs.Retry(),User(userid=1,password='test'),db)
            self.assertEqual(error.exception.status_code,409)
            result=await document_jobs.retry(job_id,document_jobs.Retry(acknowledge_unknown=True),User(userid=1,password='test'),db)
            self.assertEqual(result['data']['status'],'queued')

    async def test_cancelled_with_known_journal_resumes_without_duplicate_fee_ack(self):
        from routers import document_jobs
        job_id=await self.action(count=1)
        directory=self.root/'journal'/str(job_id);directory.mkdir(parents=True)
        (directory/'summary-0-0.json').write_text('"已返回的摘要"',encoding='utf-8')
        with patch.object(jobs,'ROOT',self.root/'journal'):
            async with self.sessions() as db:
                row=await db.get(DocumentJob,job_id);cp=json.loads(row.checkpoint_json);cp.update(remote_pending=True,pending_key='summary-0-0')
                row.status='cancelled';row.checkpoint_json=json.dumps(cp);await db.commit()
                self.assertFalse(document_jobs.response(row)['requires_confirmation'])
                response=await document_jobs.retry(job_id,document_jobs.Retry(),User(userid=1,password='test'),db)
                self.assertEqual(response['data']['status'],'queued')

    async def test_historical_summary_is_marked_after_source_change(self):
        from routers import document_jobs
        job_id=await self.action(count=1)
        async with self.sessions() as db:
            row=await db.get(DocumentJob,job_id)
            signature=json.loads(row.checkpoint_json)['source_signature']
            row.status='completed';row.result_json=json.dumps({'text':'历史摘要','source_signature':signature});await db.commit()
            self.assertTrue((await document_jobs.read(job_id,User(userid=1,password='test'),db))['data']['source_current'])
            chunk=await db.scalar(select(KnowledgeChunk));chunk.content='修订后的原文';await db.commit()
            result=(await document_jobs.read(job_id,User(userid=1,password='test'),db))['data']
            self.assertFalse(result['source_current']);self.assertEqual(result['result']['text'],'历史摘要')

    async def test_memory_replace_history_isolation_and_retry(self):
        async with self.sessions() as db:
            old,_=await user_memory.remember(db,1,'预算300元');await db.commit()
            new=await user_memory.replace_memory(db,1,old.id,'预算1500元',old.content_hash);await db.commit()
            self.assertFalse(old.active);self.assertTrue(new.active);self.assertEqual(new.supersedes_id,old.id)
            self.assertEqual((await user_memory.replace_memory(db,1,old.id,'预算1500元')).id,new.id)
            self.assertNotIn('预算300元',await user_memory.build_memory_context(db,1))
            self.assertIsNotNone(await db.get(UserMemory,old.id))
            with self.assertRaises(ValueError):await user_memory.replace_memory(db,2,new.id,'跨账号')
            with self.assertRaises(ValueError):await user_memory.replace_memory(db,1,new.id,'更新','wrong-hash')

    async def test_document_api_isolation_confirmation_and_dedup(self):
        from routers import document_jobs, index_tasks
        app=FastAPI();app.include_router(document_jobs.router);app.include_router(index_tasks.router)
        account=[1]
        async def database():
            async with self.sessions() as db:yield db
        async def current():return User(userid=account[0],password='test')
        app.dependency_overrides[get_db]=database;app.dependency_overrides[get_current_user]=current
        await self.action(count=1)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            payload={'document_id':self.doc,'kind':'summary'}
            self.assertEqual((await client.post('/api/document-jobs',json=payload)).status_code,400)
            payload['confirmed']=True
            r=await client.post('/api/document-jobs',json=payload);self.assertTrue(r.json()['existing']);job_id=r.json()['data']['id']
            account[0]=2
            for path in [f'/api/document-jobs/{job_id}',f'/api/document-jobs/estimate/{self.doc}',f'/api/knowledge/documents/{self.doc}/processing']:
                self.assertEqual((await client.get(path)).status_code,404)
            self.assertEqual((await client.post(f'/api/document-jobs/{job_id}/cancel')).status_code,404)


if __name__=='__main__':unittest.main()
