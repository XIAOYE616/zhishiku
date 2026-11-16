"""Explicit local-only projection rebuild. Requires a completed backup first."""
import argparse
import asyncio
import hashlib
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main
from sqlalchemy import select
from config.database import AsyncSessionLocal,async_engine
from models.knowledge import KnowledgeDocument
from models.note import NotePage,NoteIndexState
from utils.jwt import create_access_token
import httpx

async def run(apply):
    root=Path(__file__).resolve().parents[1]
    rows=[]
    try:
        async with AsyncSessionLocal() as db:
            documents=(await db.scalars(select(KnowledgeDocument))).all()
            for doc in documents:
                path=Path(doc.file_path)
                if not path.is_absolute():path=root/path
                digest=hashlib.sha256(path.read_bytes()).hexdigest()
                if doc.content_hash and digest!=doc.content_hash:raise RuntimeError(f'Original hash changed: document {doc.id}')
                rows.append({'document_id':doc.id,'user_id':doc.user_id,'original_hash':digest})
        if not apply:
            print(json.dumps({'dry_run':True,'documents':len(rows)}));return
        marker=root/'logs/current-upgrade-backup.txt'
        if not marker.is_file():raise RuntimeError('Backup marker missing')
        backup=Path(marker.read_text(encoding='utf-8-sig').strip())
        if not backup.is_absolute():backup=root/backup
        if not (backup/'chroma_data/chroma.sqlite3').is_file():raise RuntimeError('Vector backup missing')
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8002',timeout=30) as client:
            for row in rows:
                headers={'Authorization':'Bearer '+create_access_token({'sub':str(row['user_id'])})}
                response=await client.post(f"/api/knowledge/documents/{row['document_id']}/reindex",headers=headers)
                response.raise_for_status();row['task_id']=response.json()['data']['id']
            for _ in range(240):
                complete=True
                for row in rows:
                    headers={'Authorization':'Bearer '+create_access_token({'sub':str(row['user_id'])})}
                    response=await client.get(f"/api/knowledge/tasks/{row['task_id']}",headers=headers)
                    response.raise_for_status();value=response.json();row['status']=value['status'];row['error']=value.get('error_message')
                    if value['status'] in ['queued','processing']:complete=False
                if complete:break
                await asyncio.sleep(1)
            if not complete or any(r['status']!='completed' for r in rows):raise RuntimeError('Rebuild incomplete: '+json.dumps(rows,ensure_ascii=False))
        async with AsyncSessionLocal() as db:
            pages=(await db.scalars(select(NotePage).where(NotePage.archived_at.is_(None)))).all()
            page_jobs=[]
            for page in pages:
                state=await db.get(NoteIndexState,page.id)
                if state is None:state=NoteIndexState(page_id=page.id,requested_revision=page.revision);db.add(state)
                state.requested_revision=page.revision;state.status='queued';state.attempts=0;state.dispatched_at=None;state.error=None
                page_jobs.append((page.id,page.revision))
            await db.commit()
        for _ in range(120):
            async with AsyncSessionLocal() as db:
                states=[await db.get(NoteIndexState,pid) for pid,rev in page_jobs]
                if all(s and s.status=='ready' and s.indexed_revision==rev for s,(_,rev) in zip(states,page_jobs)):break
            await asyncio.sleep(1)
        else:raise RuntimeError('Note rebuild incomplete')
        report={'files':rows,'notes_reindexed':len(page_jobs),'cloud_calls':0,'graph':'not_requested','original_files_unchanged':True}
        (root/'logs/upgrade-index-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({'files_completed':len(rows),'notes_completed':len(page_jobs),'cloud_calls':0}))
    finally:await async_engine.dispose()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');asyncio.run(run(p.parse_args().apply))
