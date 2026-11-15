"""Prepare the first spoken sentence while the answer is still generating.

Playback starts only after a complete answer is saved. A single start/stop pair
still encloses every audio packet, preserving terminal single-turn behavior.
"""
import asyncio
import re
from contextlib import suppress
from uuid import uuid4

from services import terminal_speech as speech
from services.xiaozhi_audio import encode_wav
from services.spoken_text import spoken_text


def speech_chunks(text, limit=200):
    chunks=[]
    while text:
        end=min(limit,len(text))
        if end<len(text):
            boundaries=list(re.finditer(r'[。！？!?；;\n]',text[:end]))
            if boundaries and boundaries[-1].end()>=35:end=boundaries[-1].end()
        chunks.append(text[:end]);text=text[end:]
    return [chunk for chunk in chunks if chunk.strip()]


class SpeechPrefetch:
    def __init__(self, request_id):
        self.request_id = request_id
        self.draft = ''
        self.prefix = ''
        self.jobs = []
        self.closed = False

    def start(self, text):
        path = speech.ROOT / f'{self.request_id}-part-{uuid4().hex}.wav'
        def prepare():
            try:
                speech.synthesize(text,path)
                return encode_wav(path)
            finally:
                if self.closed:
                    with suppress(OSError):path.unlink(missing_ok=True)
                    with suppress(OSError):path.with_suffix('.voice').unlink(missing_ok=True)
        task = asyncio.create_task(asyncio.to_thread(prepare))
        self.jobs.append((task,path))
        return task

    async def offer(self, delta):
        if self.prefix or '```' in self.draft:
            return
        self.draft = (self.draft + delta)[:800]
        if '```' in self.draft:
            return
        end = re.search(r'[。！？!?；;\n]',self.draft[35:180])
        if end:
            self.prefix = spoken_text(self.draft[:35+end.end()])
            if self.prefix:self.start(self.prefix)

    async def packets(self, answer):
        answer=spoken_text(answer)
        if not answer:return
        if self.prefix and answer.startswith(self.prefix):
            chunks=[self.prefix]+speech_chunks(answer[len(self.prefix):])
            tasks={0:self.jobs[0][0]}
        else:
            chunks=speech_chunks(answer)
            tasks={0:self.start(chunks[0])}
        if len(chunks)>1:tasks[1]=self.start(chunks[1])
        for index in range(len(chunks)):
            # Cancelling a turn stops delivery immediately. Threads finish in
            # the background and their callback removes the temporary files.
            packets=await asyncio.shield(tasks.pop(index))
            if index+2<len(chunks):tasks[index+2]=self.start(chunks[index+2])
            yield packets

    def close(self):
        self.closed = True
        for task,path in self.jobs:
            def cleanup(done, path=path):
                with suppress(Exception,asyncio.CancelledError):done.exception()
                with suppress(OSError):path.unlink(missing_ok=True)
                with suppress(OSError):path.with_suffix('.voice').unlink(missing_ok=True)
            if task.done():cleanup(task)
            else:task.add_done_callback(cleanup)
