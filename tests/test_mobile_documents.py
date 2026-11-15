"""Verify mobile status metadata against real SQL in an isolated database."""
import asyncio
import unittest
from uuid import uuid4
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from config.database import async_engine
from models.user import Base, User
from models.knowledge import KnowledgeDocument, KnowledgeChunk, KnowledgeCollection, DocumentTag
from models.knowledge_task import KnowledgeTask
from routers.knowledge import list_documents


class DocumentStatusTests(unittest.IsolatedAsyncioTestCase):
    async def test_latest_task_is_user_scoped_and_keeps_empty_documents(self):
        name='zhi_mobile_test_'+uuid4().hex[:12]
        admin=create_async_engine(async_engine.url,echo=False)
        engine=None
        try:
            async with admin.begin() as connection:
                await connection.execute(text(f'CREATE DATABASE `{name}` CHARACTER SET utf8mb4'))
            engine=create_async_engine(async_engine.url.set(database=name),echo=False)
            async with engine.begin() as connection:
                await connection.run_sync(lambda sync:Base.metadata.create_all(sync,tables=[User.__table__,KnowledgeCollection.__table__,KnowledgeDocument.__table__,KnowledgeChunk.__table__,KnowledgeTask.__table__,DocumentTag.__table__]))
            sessions=async_sessionmaker(engine,expire_on_commit=False)
            async with sessions() as db:
                a,b=User(userid=1,password='test'),User(userid=2,password='test')
                db.add_all([a,b]);await db.commit()
                db.add_all([KnowledgeDocument(id=1,user_id=1,filename='failed.pdf',file_path='unused',file_type='pdf'),KnowledgeDocument(id=2,user_id=1,filename='pending.txt',file_path='unused',file_type='txt'),KnowledgeDocument(id=3,user_id=2,filename='private.txt',file_path='unused',file_type='txt')]);await db.commit()
                db.add_all([KnowledgeTask(id=1,user_id=1,document_id=1,status='queued',stage='queued',progress=0),KnowledgeTask(id=2,user_id=1,document_id=1,status='failed',stage='parsing',progress=20,error_message='解析失败'),KnowledgeTask(id=3,user_id=2,document_id=1,status='completed',stage='done',progress=100)]);await db.commit()
                response=await list_documents(collection_id=None,tag=None,current_user=a,db=db)
                items={row['id']:row for row in response['data']}
                self.assertEqual(set(items),{1,2})
                self.assertEqual(items[1]['latest_task']['task_id'],2)
                self.assertEqual(items[1]['latest_task']['error_message'],'解析失败')
                self.assertEqual(items[1]['chunk_count'],0)
                self.assertIsNone(items[2]['latest_task'])
        finally:
            if engine:await engine.dispose()
            assert name.startswith('zhi_mobile_test_') and len(name)==28
            async with admin.begin() as connection:
                await connection.execute(text(f'DROP DATABASE IF EXISTS `{name}`'))
            await admin.dispose()


if __name__=='__main__':unittest.main()
