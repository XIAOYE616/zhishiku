import asyncio
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock,patch

from services import speech_prefetch as prefetch,chat_service as chat
from schemas.chat import Chat


class LatencyTests(unittest.IsolatedAsyncioTestCase):
    async def test_retrieval_jobs_overlap_and_keep_context(self):
        knowledge_started=asyncio.Event();web_started=asyncio.Event()
        async def knowledge(*args):
            knowledge_started.set();await asyncio.wait_for(web_started.wait(),1)
            return False,'query'
        async def web(question,context,**kwargs):
            web_started.set();await asyncio.wait_for(knowledge_started.wait(),1)
            self.assertTrue(any(m['content']=='old fact' for m in context))
            return [],{'attempts':0,'searched':False,'query':question,'enough':False}
        with patch.object(chat,'get_conversation_by_id',AsyncMock(return_value=Obj(id=1))),patch.object(chat,'resolve_scope',AsyncMock()),patch.object(chat,'require_local_llm',AsyncMock()),patch.object(chat,'get_messages',AsyncMock(return_value=[])),patch.object(chat,'create_message',AsyncMock()),patch.object(chat,'build_conversation_context',AsyncMock(return_value=[{'role':'user','content':'old fact'}])),patch.object(chat,'decide_knowledge',knowledge),patch.object(chat,'search_with_context',web):
            _,context,_,_,_=await chat.prepare_chat(Chat(conversation_id=1,message='continue',use_web=True),Obj(userid=1),Obj())
        self.assertTrue(knowledge_started.is_set() and web_started.is_set())
        self.assertTrue(any(m['content']=='old fact' for m in context))

    async def test_prefetch_starts_during_generation_and_preserves_every_character(self):
        seen=[];started=threading.Event()
        def synthesize(text,path):
            seen.append(text);started.set();Path(path).write_bytes(text.encode())
        with tempfile.TemporaryDirectory() as folder,patch.object(prefetch.speech,'ROOT',Path(folder)),patch.object(prefetch.speech,'synthesize',synthesize),patch.object(prefetch,'encode_wav',lambda p:[p.read_bytes()]):
            player=prefetch.SpeechPrefetch('test')
            prefix='这是一个保留上下文的完整回答，我们先解释关键结论，然后继续补充清晰且可靠的依据。'
            await player.offer(prefix)
            self.assertTrue(await asyncio.to_thread(started.wait,1))
            answer=prefix+'后面的内容也不会遗漏。'*35
            packets=[part async for part in player.packets(answer)]
            self.assertEqual(b''.join(packet for part in packets for packet in part).decode(),answer)
            self.assertEqual(sum(map(len,seen)),len(answer))
            player.close()
            self.assertEqual(list(Path(folder).glob('*.wav')),[])

    async def test_aborted_prefetch_cleans_late_thread_output(self):
        release=threading.Event()
        def synthesize(text,path):release.wait(1);Path(path).write_bytes(b'audio')
        with tempfile.TemporaryDirectory() as folder,patch.object(prefetch.speech,'ROOT',Path(folder)),patch.object(prefetch.speech,'synthesize',synthesize),patch.object(prefetch,'encode_wav',lambda p:[p.read_bytes()]):
            player=prefetch.SpeechPrefetch('cancelled')
            await player.offer('我们先保留你刚才的问题和要求，同时分析上下文中的事实，然后给出准确的回答。')
            jobs=[task for task,_ in player.jobs]
            self.assertTrue(jobs)
            player.close();release.set()
            await asyncio.gather(*jobs);await asyncio.sleep(0)
            self.assertEqual(list(Path(folder).glob('*.wav')),[])


if __name__=='__main__':unittest.main()
