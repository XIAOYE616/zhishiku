"""Real-provider latency checks without inserting user messages."""
import asyncio
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/'.env')
from sqlalchemy import select
from config.database import AsyncSessionLocal,async_engine
from models.chat import Message
from schemas.chat import Chat
from services import chat_service as chat,terminal_speech as speech
from services.llm import stream_llm
from services.speech_prefetch import SpeechPrefetch
from services.xiaozhi_audio import encode_wav,OpusInput


async def voice_case(prefetched):
    started=time.perf_counter();first_token=None;answer=''
    player=SpeechPrefetch('latency-check') if prefetched else None
    try:
        async for delta in stream_llm([{'role':'user','content':'用约200个汉字、四个自然段介绍如何安排一天的学习计划。直接回答，不用列表，不用标题。'}]):
            if first_token is None:first_token=time.perf_counter()
            answer+=delta
            if player:await player.offer(delta)
        generated=time.perf_counter()
        if player:
            groups=player.packets(answer)
        else:
            path=Path('logs/voice-preview/latency-baseline.wav')
            await asyncio.to_thread(speech.synthesize,answer,path)
            async def full():yield await asyncio.to_thread(encode_wav,path)
            groups=full()
        first_audio=None;decoded=0;decoder=OpusInput()
        async for packets in groups:
            if first_audio is None:first_audio=time.perf_counter()
            decoded+=sum(len(decoder.decode(packet)) for packet in packets)
        assert decoded>3200
        return {'mode':'prefetch' if player else 'whole-answer','characters':len(answer),
                'first_token_ms':round((first_token-started)*1000),'generation_ms':round((generated-started)*1000),
                'first_audio_ms':round((first_audio-started)*1000),'decoded_pcm_bytes':decoded}
    finally:
        if player:player.close()


async def main():
    async_engine.echo=False
    report={}
    try:
        async with AsyncSessionLocal() as db:
            question=await db.get(Message,230)
            if question and question.conversation_id==32:
                with patch.object(chat,'create_message',AsyncMock()),patch.object(chat,'get_messages',AsyncMock(return_value=[question])):
                    _,context,_,timings,_=await chat.prepare_chat(Chat(conversation_id=32,message=question.content,use_web=True),SimpleNamespace(userid=10086),db)
                start=time.perf_counter();first=None
                async for delta in stream_llm(context):
                    if first is None:first=time.perf_counter()
                report['search_replay']={**timings,'model_first_token_ms':round((first-start)*1000),
                    'first_token_ms':round(timings['prepare_ms']+(first-start)*1000)}
        report['voice']=[await voice_case(False),await voice_case(True)]
        Path('logs/reply-latency-real.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=True),flush=True)
    finally:
        await async_engine.dispose()


if __name__=='__main__':asyncio.run(main())
