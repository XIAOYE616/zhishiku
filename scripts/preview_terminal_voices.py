"""Generate audition files only; does not change the active device voice."""
import asyncio
import json
from pathlib import Path

import av
import edge_tts

ROOT = Path(__file__).resolve().parents[1] / 'logs' / 'voice-preview'
TEXT = '你好，我是你的智识库助手。今天的计划已经准备好了，我们可以先完成最重要的一件事。如果遇到问题，慢慢说，我会陪你一起梳理。'


async def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    results = []
    for name, voice, rate, pitch in [
        ('A-xiaoxiao', 'zh-CN-XiaoxiaoNeural', '-5%', '-2Hz'),
        ('B-xiaoyi', 'zh-CN-XiaoyiNeural', '-3%', '+0Hz'),
    ]:
        target = ROOT / f'{name}.mp3'
        try:
            await asyncio.wait_for(edge_tts.Communicate(TEXT, voice, rate=rate, pitch=pitch).save(str(target)), timeout=45)
            with av.open(str(target)) as audio:
                frames = list(audio.decode(audio=0))
                duration = sum(f.samples / f.sample_rate for f in frames)
            if duration < 1:
                raise ValueError('Empty preview audio')
            results.append(dict(name=name, voice=voice, rate=rate, pitch=pitch, seconds=round(duration, 2), path=str(target)))
            print(name, 'OK', round(duration, 2), flush=True)
        except Exception as error:
            target.unlink(missing_ok=True)
            results.append(dict(name=name, error=type(error).__name__, detail=str(error)))
            print(name, type(error).__name__, str(error), flush=True)
    (ROOT / 'manifest.json').write_text(json.dumps({'text':TEXT,'results':results}, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    asyncio.run(main())
