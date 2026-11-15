"""Read-only real-provider replay; never inserts messages into user history."""
import asyncio
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1] / '.env')
from sqlalchemy import select
from config.database import AsyncSessionLocal, async_engine
from models.chat import Message
from services.contextual_search import search_with_context
from services.llm import ask_llm
from services import chat_service as chat
from schemas.chat import Chat


async def main():
    async_engine.echo = False
    records = []
    try:
        async with AsyncSessionLocal() as db:
            rows = (await db.scalars(select(Message).where(Message.conversation_id==31).order_by(Message.created_at,Message.id))).all()
        for wanted in (224,226,228):
            position = next(i for i,m in enumerate(rows) if m.id==wanted)
            question = rows[position].content
            context = [{'role':m.role,'content':m.content} for m in rows[:position+1]]
            captured={}
            async def audited_search(*args,**kwargs):
                found,info=await search_with_context(*args,**kwargs)
                captured.update(results=found,info=info)
                return found,info
            # Replay the actual shared preparation path against read-only history.
            # Suppress only insertion of a duplicate current question.
            async with AsyncSessionLocal() as db:
                with patch.object(chat,'create_message',AsyncMock()),patch.object(chat,'get_messages',AsyncMock(return_value=rows[:position+1])),patch.object(chat,'search_with_context',audited_search):
                    _,final,_,_,_=await chat.prepare_chat(Chat(conversation_id=31,message=question,use_web=True),SimpleNamespace(userid=10086),db)
            results,info=captured['results'],captured['info']
            answer = await ask_llm(final,max_tokens=1000,timeout=45)
            records.append({'question':question,'search':info,'sources':[{'title':r['title'],'url':r['url']} for r in results],'answer':answer})
            print(json.dumps({'question':question,'query':info['query'],'searched':info['searched'],'attempts':info['attempts'],'enough':info['enough'],'sources':len(results)},ensure_ascii=True),flush=True)
        path=Path('logs/contextual-search-real-replay.json')
        path.write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
    finally:
        await async_engine.dispose()


if __name__=='__main__':asyncio.run(main())
