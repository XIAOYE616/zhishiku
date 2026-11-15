"""Live smoke checks, using local credentials without printing them."""
import json
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

HERE = Path(__file__).resolve().parent
PRIVATE = HERE / '.private'
bridge = json.loads((PRIVATE / 'bridge.json').read_text(encoding='utf-8'))
keys = json.loads((PRIVATE / 'dify-api.json').read_text(encoding='utf-8'))
session = requests.Session()
session.trust_env = False
headers = {'Authorization': 'Bearer ' + bridge['api_key']}
results = []


def check(name, condition):
    if not condition:
        raise AssertionError(name)
    results.append({'check': name, 'passed': True})
    print('PASS: ' + name, flush=True)


def chat(query, conversation_id='', web='关闭', mode='快速'):
    before = time.monotonic()
    response = session.post('http://localhost:8088/v1/chat-messages',
        headers={'Authorization': 'Bearer ' + keys['app_token']},
        json={'inputs': {'web_search': web, 'mode': mode}, 'query': query,
              'response_mode': 'streaming', 'user': 'deployment-smoke',
              'conversation_id': conversation_id}, stream=True, timeout=(10, 180))
    response.raise_for_status()
    answer, metadata, cid, events = '', {}, '', []
    response.encoding = 'utf-8'
    for line in response.iter_lines(decode_unicode=True):
        if not line or not line.startswith('data: '):
            continue
        data = json.loads(line[6:])
        event = data.get('event')
        events.append(event)
        if event == 'error':
            raise RuntimeError('Dify workflow error: ' + data.get('message', 'unknown'))
        if event in ('message', 'agent_message'):
            answer += data.get('answer', '')
            cid = data.get('conversation_id', cid)
        if event == 'message_end':
            metadata = data.get('metadata', {})
        if event == 'workflow_finished' and data.get('data', {}).get('status') == 'failed':
            raise RuntimeError('Dify workflow failed: ' + str(data['data'].get('error')))
    if not answer:
        raise RuntimeError('No answer returned. Events: ' + str(events))
    print(json.dumps({'query': query, 'answer': answer, 'seconds': round(time.monotonic() - before, 2),
                      'references': [item.get('document_name') for item in metadata.get('retriever_resources', [])]}, ensure_ascii=False), flush=True)
    return answer, metadata, cid


def main():
    check('bridge rejects missing credentials', session.post('http://127.0.0.1:8006/context', json={'query': '现在几点'}).status_code == 401)
    check('bridge rejects incorrect credentials', session.post('http://127.0.0.1:8006/context', headers={'Authorization': 'Bearer wrong'}, json={'query': '现在几点'}).status_code == 401)
    check('other account cannot be retrieved', session.post('http://127.0.0.1:8006/retrieval', headers=headers, json={'knowledge_id': 'zhishiku-user-1234', 'query': '项目'}).status_code == 404)
    response = session.post('http://127.0.0.1:8006/retrieval', headers=headers, json={'knowledge_id': 'zhishiku-user-10086', 'query': '项目'})
    check('10086 retrieval responds with records', response.status_code == 200 and isinstance(response.json().get('records'), list))
    response = session.post('http://127.0.0.1:8006/context', headers=headers, json={'query': '解释 "RRF"\n以及中文检索'})
    check('quoted multiline Chinese query is accepted', response.status_code == 200 and 'context' in response.json())
    check('original upload web page responds', session.get('http://127.0.0.1:8002/', timeout=30).status_code == 200)
    answer, _, cid = chat('现在几点了？')
    now = datetime.now(ZoneInfo('Asia/Shanghai'))
    check('Dify clock uses actual Beijing date and hour', f'{now.year}' in answer and (f'{now.hour:02}' in answer))
    answer, metadata, cid = chat('请用三点介绍智识库的主要功能，并标明资料来源。', cid)
    check('Chinese project answer streams', len(answer) > 50 and '智识库' in answer)
    check('project answer has real knowledge citations', bool(metadata.get('retriever_resources')))
    answer, _, cid = chat('上一个问题中，这个项目采用什么后端框架？一句话回答。', cid)
    check('conversation follow-up works', 'FastAPI' in answer)
    answer, _, _ = chat('联网查找 Dify 官方网站，给出官网链接和一句简介。', web='开启')
    check('web-search mode returns a clear result or failure', 'dify' in answer.lower() or '联网' in answer)
    (HERE / 'verification.json').write_text(json.dumps({'checked_at': datetime.now().astimezone().isoformat(), 'results': results}, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
