"""Real local retrieval on labelled synthetic fixtures; never calls answer LLMs."""
import asyncio,json,sys,tempfile,time
from pathlib import Path
from unittest.mock import patch,AsyncMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker
import chromadb
from models.user import Base,User
from models.knowledge import KnowledgeDocument,KnowledgeChunk
from models.knowledge_task import KnowledgeTask
from services import vector_store,hybrid_retriever,rag
from services.embedding import embed_texts

async def main():
    root=Path(__file__).resolve().parents[1]
    data=json.loads((root/'bench/controlled-rag-v1.json').read_text(encoding='utf-8-sig'))
    engine=create_async_engine('sqlite+aiosqlite:///:memory:');sessions=async_sessionmaker(engine,expire_on_commit=False)
    with tempfile.TemporaryDirectory(dir=root/'logs',prefix='rag-evaluation-') as folder:
        assert Path(folder).resolve().is_relative_to(root/'logs')
        client=chromadb.PersistentClient(path=folder);collection=client.get_or_create_collection('controlled',metadata={'hnsw:space':'cosine'})
        try:
            async with engine.begin() as c:await c.run_sync(lambda sync:Base.metadata.create_all(sync))
            async with sessions() as db:
                db.add(User(userid=1,password='fixture'))
                for doc in range(1,11):db.add(KnowledgeDocument(id=doc,user_id=1,filename=f'受控资料{doc}.txt',file_path='fixture',file_type='txt'))
                for src in data['sources']:db.add(KnowledgeChunk(id=src['id'],document_id=src['document_id'],content=src['content'],chunk_index=src['id']))
                await db.commit()
            vectors=await asyncio.to_thread(embed_texts,[s['content'] for s in data['sources']])
            collection.upsert(ids=[f"chunk-{s['id']}" for s in data['sources']],documents=[s['content'] for s in data['sources']],embeddings=vectors,
                metadatas=[{'user_id':1,'document_id':s['document_id'],'chunk_id':s['id']} for s in data['sources']])
            rows=[]
            with patch.object(vector_store,'collection',collection),patch.object(hybrid_retriever,'get_rag_cache',AsyncMock(return_value=None)),patch.object(hybrid_retriever,'set_rag_cache',AsyncMock()):
                async with sessions() as db:
                    for item in data['questions']:
                        begin=time.perf_counter();chunks=await hybrid_retriever.hybrid_search(db,1,item['question'],limit=5);elapsed=(time.perf_counter()-begin)*1000
                        expected=set(item['expected_chunk_ids']);ids=[c['chunk_id'] for c in chunks]
                        rank=next((i for i,cid in enumerate(ids,1) if cid in expected),None)
                        rows.append({'question':item['question'],'expected_ids':sorted(expected),'retrieved_ids':ids,'answerable':not item['unanswerable'],
                            'recall_at_5':len(expected.intersection(ids))/len(expected) if expected else None,'reciprocal_rank':1/rank if rank else 0,'latency_ms':round(elapsed,2)})
            positive=[r for r in rows if r['answerable']];latency=sorted(r['latency_ms'] for r in rows)
            report={'dataset_type':'synthetic-controlled','questions':len(rows),'answerable_questions':len(positive),
                'recall_at_5':sum(r['recall_at_5'] for r in positive)/len(positive),'mrr':sum(r['reciprocal_rank'] for r in positive)/len(positive),
                'retrieval_p50_ms':latency[len(latency)//2],'retrieval_p95_ms':latency[int((len(latency)-1)*.95)],
                'answer_generation_evaluated':False,'citation_faithfulness_evaluated':False,'cloud_calls':0,
                'negative_case_notice':'无答案题只检查返回的候选；拒答和生成正确性需另做带答案的业务评测，不能据此宣称模型不幻觉。','rows':rows}
            (root/'logs/controlled-rag-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps({k:v for k,v in report.items() if k not in ['rows','negative_case_notice']},ensure_ascii=True))
        finally:
            await engine.dispose();client.delete_collection('controlled');client._system.stop()
            from chromadb.api.shared_system_client import SharedSystemClient
            SharedSystemClient.clear_system_cache()

if __name__=='__main__':asyncio.run(main())
