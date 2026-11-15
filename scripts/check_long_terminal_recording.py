"""Exercise >20-second ASR without adding a conversation or changing devices."""
import asyncio
import json
import sys
import wave
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/'.env')
from services import terminal_speech as speech


async def main():
    with wave.open('logs/voice-preview/A-xiaoxiao-device.wav','rb') as audio:
        assert (audio.getframerate(),audio.getnchannels(),audio.getsampwidth())==(16000,1,2)
        pcm=audio.readframes(audio.getnframes())*2
    seconds=len(pcm)/32000
    assert 20<seconds<120
    try:
        text=await speech.transcribe(pcm,max_seconds=120)
        report={'seconds':round(seconds,2),'recognized':bool(text),'text':text,'greetings':text.count('你好')}
        Path('logs/terminal-long-recording.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({k:v for k,v in report.items() if k!='text'}))
    finally:
        await asyncio.to_thread(speech.close_speech_worker)


if __name__=='__main__':asyncio.run(main())
