"""Authenticated, bounded browser recording transcription; no conversation writes."""
import asyncio
import io
import logging
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from dependencies.auth import get_current_user
from models.user import User
from services import terminal_speech

router=APIRouter(prefix='/api/speech',tags=['speech'])
MAX_BYTES=5*1024*1024
_decode_gate=asyncio.Semaphore(2)
logger=logging.getLogger('uvicorn.error')


def decode_recording(data):
    import av
    output=bytearray()
    with av.open(io.BytesIO(data)) as container:
        if not container.streams.audio:raise ValueError('录音中没有音轨')
        resampler=av.AudioResampler(format='s16',layout='mono',rate=16000)
        for frame in container.decode(audio=0):
            for converted in resampler.resample(frame):
                output.extend(converted.to_ndarray().astype('<i2',copy=False).tobytes())
                if len(output)>672000:raise ValueError('录音不能超过20秒')
        for converted in resampler.resample(None):
            output.extend(converted.to_ndarray().astype('<i2',copy=False).tobytes())
    if len(output)>672000:raise ValueError('录音不能超过20秒')
    # Allow container padding around the 20-second recorder boundary.
    return bytes(output[:640000])


@router.post('/transcribe')
async def transcribe(file:UploadFile=File(...),user:User=Depends(get_current_user)):
    data=await file.read(MAX_BYTES+1)
    if len(data)>MAX_BYTES:raise HTTPException(413,'录音文件不能超过5MB')
    if not data:raise HTTPException(422,'录音为空，请重新录制')
    try:
        async with _decode_gate:
            pcm=await asyncio.wait_for(asyncio.to_thread(decode_recording,data),15)
        text=await asyncio.wait_for(terminal_speech.transcribe(pcm),90)
        return {'text':text}
    except asyncio.TimeoutError as error:
        raise HTTPException(504,'语音处理超时，请稍后重试') from error
    except ValueError as error:
        raise HTTPException(422,str(error).replace('请按住 K3 说话','请重新录音')) from error
    except Exception as error:
        logger.exception('browser speech decoding or recognition failed')
        raise HTTPException(422,'录音格式不支持或语音服务不可用，请重新录制') from error
