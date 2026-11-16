"""Regression for late cache writers, empty results and atomic publication."""
import asyncio
import json
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock,Mock,patch
from sqlalchemy import select,text
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker
import main
from models.user import Base,User
from models.knowledge import KnowledgeDocument,KnowledgeChunk
from models.knowledge_task import KnowledgeTask
from models.note import NoteIndexState
from services import cache,hybrid_retriever as hybrid,notes,note_index
from services.knowledge_revision import snapshot_revision,bump_revision
from services.task_runtime import claim,LeaseLost
from crud.knowledge_task import create_task
from schemas.note import NoteCreate,NoteSave,NoteMove,RetrievalScope


def body(value):
    return {'type':'doc','content':[{'type':'paragraph','attrs':{'blockId':'b1'},'content':[{'type':'text','text':value}]}]}


class CacheGeneration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.engine=create_async_engine('sqlite+aiosqlite:///'+str(self.root/'db.sqlite'))
        async with self.engine.begin() as c:await c.run_sync(Base.metadata.create_all)
        self.sessions=async_sessionmaker(self.engine,expire_on_commit=False)
        async with self.sessions() as db:
            db.add_all([User(userid=1,password='test'),User(userid=2,password='test')]);await db.flush()
            db.add(KnowledgeDocument(id=1,user_id=1,filename='旧资料.txt',file_path='fixture',file_type='txt'));await db.flush()
            db.add(KnowledgeChunk(id=1,document_id=1,chunk_index=0,content='原预算300元'));await db.commit()
        self.values={};self.reads=[];self.writes=[]
        async def get(key):self.reads.append(key);return self.values.get(key)
        async def set_(key,value,ex):self.writes.append(key);self.values[key]=value
        self.redis=Mock();self.redis.get=AsyncMock(side_effect=get);self.redis.set=AsyncMock(side_effect=set_)
        self.stack=ExitStack();self.stack.enter_context(patch.object(cache,'get_cache_client',return_value=self.redis))
        self.stack.enter_context(patch.object(hybrid,'extract_keywords',return_value=['预算']))
        self.stack.enter_context(patch.object(hybrid,'_keyword_results',AsyncMock(return_value=[])))
        self.stack.enter_context(patch.object(hybrid,'rerank_chunks',side_effect=lambda q,rows,limit:rows[:limit]))

    async def asyncTearDown(self):
        self.stack.close();await self.engine.dispose();self.temp.cleanup()

    async def retrieve(self,**kwargs):
        async with self.sessions() as db:return await hybrid.hybrid_search(db,kwargs.pop('user',1),'预算',**kwargs)

    def candidate(self,cid=1,document=1):
        return {'chunk_id':cid,'document_id':document,'filename':'资料','content':'预算300元' if cid==1 else '新预算1500元'}

    async def test_late_old_writer_cannot_repopulate_new_generation(self):
        started,release=asyncio.Event(),asyncio.Event();calls=0
        async def recall(*args,**kwargs):
            nonlocal calls
            calls+=1
            if calls==1:
                started.set();await release.wait();return [self.candidate()]
            return [self.candidate(2,2)]
        with patch.object(hybrid,'retrieve_knowledge',AsyncMock(side_effect=recall)):
            old=asyncio.create_task(self.retrieve());await started.wait()
            async with self.sessions() as db:
                db.add(KnowledgeDocument(id=2,user_id=1,filename='新资料.txt',file_path='fixture',file_type='txt'));await db.flush()
                db.add(KnowledgeChunk(id=2,document_id=2,chunk_index=0,content='新预算1500元'))
                await bump_revision(db,1);await db.commit()
            release.set();self.assertEqual((await old)[0]['chunk_id'],1)
            old_key=self.writes[-1]
            self.assertEqual((await self.retrieve())[0]['chunk_id'],2)
            new_key=self.writes[-1];self.assertNotEqual(old_key,new_key)
            self.assertEqual((await self.retrieve())[0]['chunk_id'],2);self.assertEqual(calls,2)
            self.assertIn(old_key,self.values) # Even retaining the late old value is safe.

    async def test_pending_empty_cache_not_reused_after_worker_publication(self):
        async with self.sessions() as db:
            task=await create_task(db,1,1);tid=task.id;before=await snapshot_revision(db,1)
        with patch.object(hybrid,'retrieve_knowledge',AsyncMock(return_value=[self.candidate()])) as recall:
            self.assertEqual(await self.retrieve(),[]);empty_key=self.writes[-1]
            lease=await claim(KnowledgeTask,tid,self.sessions)
            await lease.progress('completed',100,status='completed')
            async with self.sessions() as db:self.assertGreater(await snapshot_revision(db,1),before)
            self.assertEqual((await self.retrieve())[0]['chunk_id'],1)
            self.assertNotEqual(empty_key,self.writes[-1]);self.assertEqual(recall.await_count,2)

    async def test_atomic_increment_concurrency_rollback_and_user_isolation(self):
        async def increment():
            async with self.sessions() as db:await bump_revision(db,1);await db.commit()
        await asyncio.gather(*(increment() for _ in range(8)))
        async with self.sessions() as db:
            self.assertEqual(await snapshot_revision(db,1),8);self.assertEqual(await snapshot_revision(db,2),0)
            await bump_revision(db,1);await db.rollback()
            self.assertEqual(await snapshot_revision(db,1),8)

    async def test_owner_scope_and_limit_remain_part_of_cache_identity(self):
        with patch.object(hybrid,'retrieve_knowledge',AsyncMock(return_value=[])):
            await self.retrieve();key=self.writes[-1]
            await self.retrieve(user=2);self.assertNotEqual(key,self.writes[-1])
            await self.retrieve(limit=1);self.assertNotEqual(key,self.writes[-1])
            await self.retrieve(scope=RetrievalScope(type='files'));self.assertNotEqual(key,self.writes[-1])

    async def test_redis_unavailable_does_not_lose_generation_update(self):
        from redis.exceptions import ConnectionError
        with patch.object(hybrid,'retrieve_knowledge',AsyncMock(return_value=[self.candidate()])):
            await self.retrieve();old_key=self.writes[-1]
            self.redis.get.side_effect=ConnectionError('offline');self.redis.set.side_effect=ConnectionError('offline')
            async with self.sessions() as db:await bump_revision(db,1);await db.commit()
            self.assertEqual((await self.retrieve())[0]['chunk_id'],1)
            self.assertIn(old_key,self.values)
            self.redis.get.side_effect=lambda key:self.values.get(key)
            self.redis.set.side_effect=lambda key,value,ex:self.values.__setitem__(key,value)
            before=self.redis.set.await_count
            await self.retrieve();self.assertGreater(self.redis.set.await_count,before)

    async def test_cancelled_lease_cannot_publish_generation(self):
        async with self.sessions() as db:task=await create_task(db,1,1);tid=task.id
        lease=await claim(KnowledgeTask,tid,self.sessions)
        async with self.sessions() as db:
            task=await db.get(KnowledgeTask,tid);task.status='cancelled';task.lease_token=None;await db.commit()
            before=await snapshot_revision(db,1)
        with self.assertRaises(LeaseLost):await lease.progress('completed',100,status='completed')
        async with self.sessions() as db:self.assertEqual(await snapshot_revision(db,1),before)

    async def test_note_save_archive_restore_move_and_publish_advance_generation(self):
        async with self.sessions() as db:
            page=await notes.create_page(db,1,NoteCreate(title='笔记',body_json=body('原笔记')));pid=page.id
            first=await snapshot_revision(db,1);self.assertGreater(first,0)
            await notes.save_page(db,1,pid,NoteSave(base_revision=1,title='修改',body_json=body('新笔记')))
            second=await snapshot_revision(db,1);self.assertGreater(second,first)
            await notes.move_page(db,1,pid,NoteMove());third=await snapshot_revision(db,1);self.assertGreater(third,second)
            await notes.archive_page(db,1,pid);fourth=await snapshot_revision(db,1);self.assertGreater(fourth,third)
            await notes.archive_page(db,1,pid,restore=True);fifth=await snapshot_revision(db,1);self.assertGreater(fifth,fourth)
        collection=Mock()
        with patch.object(note_index,'AsyncSessionLocal',self.sessions),patch.object(note_index,'note_collection',return_value=collection),patch('services.embedding.embed_texts',return_value=[[0.1]*512]):
            self.assertEqual(await note_index.index_page(pid,2),'ready')
        async with self.sessions() as db:
            self.assertGreater(await snapshot_revision(db,1),fifth)
            state=await db.get(NoteIndexState,pid);self.assertEqual(state.status,'ready')
            before=await snapshot_revision(db,1)
        with patch.object(note_index,'AsyncSessionLocal',self.sessions):
            self.assertEqual(await note_index.index_page(pid,2),'ready')
        async with self.sessions() as db:self.assertEqual(await snapshot_revision(db,1),before)

    async def test_reindex_same_note_revision_changes_generation(self):
        async with self.sessions() as db:
            page=await notes.create_page(db,1,NoteCreate(title='重建',body_json=body('正文')));pid=page.id
            state=await db.get(NoteIndexState,pid);state.status='ready';state.indexed_revision=1;await db.commit()
            before=await snapshot_revision(db,1)
            await notes.queue_index(db,page);await db.commit()
            self.assertGreater(await snapshot_revision(db,1),before)

    async def test_user_migration_repeatable_and_existing_rows_start_at_zero(self):
        from services.upgrade_migration import migrate_upgrade
        engine=create_async_engine('sqlite+aiosqlite:///:memory:')
        try:
            async with engine.begin() as c:
                await c.execute(text('CREATE TABLE user (userid INTEGER PRIMARY KEY, password TEXT)'))
                await c.execute(text("INSERT INTO user VALUES (9,'test')"))
                await c.run_sync(migrate_upgrade);await c.run_sync(migrate_upgrade)
                self.assertEqual(await c.scalar(text('SELECT rag_revision FROM User WHERE userid=9')),0)
        finally:await engine.dispose()

if __name__=='__main__':unittest.main()
