"""Explicit live verification: one search, then reuse evidence for the second normal answer.

Creates and removes only its own temporary conversation under the local account.
No passwords or tokens are printed or written to the report.
"""
import argparse
import asyncio
import base64
import json
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from utils.jwt import create_access_token


async def run():
    cid=None
    report={'question':'看看今天的科技新闻','final_answer_calls_expected':2,'new_searches_at_most':1,'requests':[]}
    async with httpx.AsyncClient(base_url='http://127.0.0.1:8002',timeout=35,trust_env=False,
        headers={'Authorization':'Bearer '+create_access_token({'sub':'10086'})}) as client:
        for _ in range(30):
            try:
                ready=await client.get('/api/user/me')
                if ready.status_code in (502,503):
                    await asyncio.sleep(1);continue
                ready.raise_for_status();break
            except httpx.ConnectError:
                await asyncio.sleep(1)
        else: raise RuntimeError('Local API did not become ready')
        try:
            created=await client.post('/api/conversations',json={'title':'临时验收：新闻关键词修复'})
            created.raise_for_status();cid=created.json()['data']['id']
            for attempt in range(2):
                start=time.perf_counter();text='';first=None
                async with client.stream('POST','/api/chat/stream',json={
                    'conversation_id':cid,'message':report['question'],'use_web':True,'knowledge_mode':'off'}) as response:
                    response.raise_for_status()
                    async for piece in response.aiter_text():
                        if piece and first is None:first=(time.perf_counter()-start)*1000
                        text+=piece
                    encoded=response.headers.get('x-knowledge-sources','')
                    sources=json.loads(base64.urlsafe_b64decode(encoded+'='*(-len(encoded)%4))) if encoded else []
                    assert response.headers.get('x-response-route')=='normal'
                    assert response.headers.get('x-fast-reply')=='0'
                    assert response.headers.get('x-web-search-policy')=='single'
                    assert response.headers.get('x-intent-routing')=='disabled'
                    assert response.headers.get('x-web-search-attempts')==('1' if attempt==0 else '0')
                    if attempt==1:assert response.headers.get('x-tool-cache-hit')=='1'
                assert sources and text.strip(), 'No source evidence returned; see provider coverage and service diagnostics'
                assert any('\u4e00'<=ch<='\u9fff' for ch in text), 'Expected Chinese answer'
                assert all('earnings' not in source.get('title','').lower() for source in sources)
                report['requests'].append({'first_byte_ms':round(first,1),'sources':sources,'answer':text})
            assert report['requests'][0]['sources']==report['requests'][1]['sources']
            # Evidence is cached; each turn still receives one normal model answer.
            report['repeated_request_cached']=True
            saved=await client.get(f'/api/conversations/{cid}/messages');saved.raise_for_status()
            assistant=[row for row in saved.json()['data'] if row['role']=='assistant']
            assert len(assistant)==2 and all(row.get('sources') for row in assistant)
            report['persisted_sources']=True
        finally:
            if cid is not None:
                deleted=await client.delete(f'/api/conversations/{cid}');deleted.raise_for_status()
                report['temporary_conversation_removed']=True
            Path('logs/single-search-live-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'status':'verified','sources':[len(r['sources']) for r in report['requests']],
        'repeated_request_cached':report['repeated_request_cached'],'temporary_conversation_removed':report.get('temporary_conversation_removed')},ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--run',action='store_true');args=parser.parse_args()
    if not args.run:parser.error('Pass --run to allow one real search and two normal answers.')
    asyncio.run(run())
