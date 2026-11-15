import io
import unittest
import wave
from unittest.mock import AsyncMock,patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from dependencies.auth import get_current_user
from models.user import User
from routers import speech


def wav(seconds=1):
    target=io.BytesIO()
    with wave.open(target,'wb') as file:
        file.setnchannels(1);file.setsampwidth(2);file.setframerate(16000);file.writeframes(b'\x10\x10'*16000*seconds)
    return target.getvalue()


class SpeechTests(unittest.TestCase):
    def app(self,authenticated=True):
        app=FastAPI();app.include_router(speech.router)
        if authenticated:app.dependency_overrides[get_current_user]=lambda:User(userid=1,password='test')
        return TestClient(app)

    def test_authentication_required(self):
        with self.app(False) as client:self.assertEqual(client.post('/api/speech/transcribe',files={'file':('a.wav',wav())}).status_code,401)

    def test_real_wav_decode_and_text_only_response(self):
        with self.app() as client,patch.object(speech.terminal_speech,'transcribe',AsyncMock(return_value='请帮我总结资料')) as recognize:
            response=client.post('/api/speech/transcribe',files={'file':('a.wav',wav(),'audio/wav')})
        self.assertEqual(response.json(),{'text':'请帮我总结资料'})
        self.assertEqual(len(recognize.call_args.args[0]),32000)

    def test_empty_invalid_long_and_oversize_rejected(self):
        with self.app() as client:
            for data,expected in [(b'',422),(b'not audio',422),(wav(22),422),(b'x'*(5*1024*1024+1),413)]:
                self.assertEqual(client.post('/api/speech/transcribe',files={'file':('a.wav',data)}).status_code,expected)


if __name__=='__main__':unittest.main()
