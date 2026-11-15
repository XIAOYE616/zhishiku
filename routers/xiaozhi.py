"""XiaoZhi 2.2.6 OTA configuration + raw Opus WebSocket v1 LAN adapter."""
import asyncio
import json
import logging
import secrets
import time
from contextlib import suppress
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect

from config.database import AsyncSessionLocal
from crud.conversation import create_conversation
from models.device_terminal import VoiceTurn
from routers.device_terminal import selected, complete_text_turn, set_turn
from services import terminal_speech as speech
from services.terminal_tools import needs_web
from services.xiaozhi_audio import OpusInput, Utterance, encode_wav
from services.speech_prefetch import SpeechPrefetch
from services.spoken_text import spoken_text

router = APIRouter(prefix='/api/xiaozhi', tags=['xiaozhi'])
CONFIG = Path(__file__).resolve().parents[1] / 'hardware/xiaozhi.local.json'
logger = logging.getLogger('uvicorn.error')
connections = set()
ota_observation = {'last_request_at': None, 'last_success_at': None, 'last_result': 'not_seen'}


def config():
    try:
        return json.loads(CONFIG.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise HTTPException(503, '小智尚未配对')


def check_identity(headers, settings):
    if headers.get('client-id') != settings['client_id']:
        raise HTTPException(401, '设备未配对')


@router.get('/ota/', operation_id='xiaozhi_ota_get')
@router.post('/ota/', operation_id='xiaozhi_ota_post')
async def ota(request: Request, key: str = ''):
    settings = config()
    ota_observation['last_request_at'] = int(time.time())
    if request.headers.get('client-id') != settings['client_id']:
        ota_observation['last_result'] = 'device_identity_mismatch'
        logger.warning('xiaozhi OTA rejected: device identity mismatch')
        raise HTTPException(401, '设备未配对')
    if not secrets.compare_digest(key, settings['pairing_key']):
        ota_observation['last_result'] = 'pairing_key_mismatch'
        logger.warning('xiaozhi OTA rejected: pairing key mismatch')
        raise HTTPException(401, '配对地址无效')
    ota_observation.update(last_success_at=int(time.time()), last_result='configured')
    logger.info('xiaozhi OTA configured transport=websocket version=1')
    # No firmware URL is returned: this endpoint configures transport only.
    return {'websocket': {'url': settings['server_url'].replace('http://', 'ws://').replace('https://', 'wss://') + '/api/xiaozhi/ws',
                          'token': settings['token'], 'version': 1},
            'server_time': {'timestamp': int(time.time()*1000), 'timezone_offset': 480}}


@router.get('/health')
async def health():
    return {'service': 'zhishiku-xiaozhi', 'connected_devices': len(connections), 'ota': dict(ota_observation)}


@router.websocket('/ws')
async def websocket(ws: WebSocket):
    try:
        settings = config()
        check_identity(ws.headers, settings)
        if not secrets.compare_digest(ws.headers.get('authorization', ''), 'Bearer ' + settings['token']):
            raise HTTPException(401)
    except HTTPException:
        await ws.close(code=1008)
        return
    identity = settings['client_id']
    if identity in connections:
        await ws.close(code=1013)
        return
    await ws.accept()
    connections.add(identity)
    session_id = str(uuid4())
    task = None
    listening = False
    decoder = None
    utterance = None
    single_turn = False
    submitted = False
    last_vad_log = 0
    send_lock = asyncio.Lock()

    async def send(kind, **values):
        async with send_lock:
            payload = {'type': kind, 'session_id': session_id, **values}
            if single_turn:
                payload['request_id'] = session_id
            await ws.send_json(payload)

    async def cancel():
        nonlocal task, listening, utterance
        listening = False
        utterance = None
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError, WebSocketDisconnect, RuntimeError):
                await task
            task = None

    async def answer(pcm):
        rid = session_id if single_turn else str(uuid4())
        saved = False
        prefetch = SpeechPrefetch(rid)
        started = time.perf_counter()
        packets_sent = 0
        playback_started = False
        try:
            async with asyncio.timeout(240):
                text = await speech.transcribe(pcm,max_seconds=Utterance.MAX_SECONDS)
                recognized_at = time.perf_counter()
                await send('stt', text=text)
                logger.info('xiaozhi recognized chars=%d request=%s', len(text), rid)
                async with AsyncSessionLocal() as db:
                    state = await selected(db, settings['user_id'])
                    if not state.conversation_id:
                        conversation = await create_conversation(db, settings['user_id'], '小智语音对话')
                        state.conversation_id = conversation.id
                        await db.commit()
                    turn = VoiceTurn(request_id=rid, user_id=settings['user_id'], conversation_id=state.conversation_id,
                                     status='generating', transcript=text)
                    db.add(turn)
                    await db.commit()
                    saved = True
                    await complete_text_turn(db, turn, text, search_mode='auto',on_delta=prefetch.offer)
                    answer_text = turn.answer
                generated_at = time.perf_counter()
                async for packets in prefetch.packets(answer_text):
                    if not playback_started:
                        playback_started = True
                        logger.info('xiaozhi_latency request=%s asr_ms=%.0f answer_ms=%.0f audio_wait_ms=%.0f first_audio_ms=%.0f',rid,
                                    (recognized_at-started)*1000,(generated_at-recognized_at)*1000,
                                    (time.perf_counter()-generated_at)*1000,(time.perf_counter()-started)*1000)
                        await send('tts', state='start')
                        await send('tts', state='sentence_start', text=spoken_text(answer_text))
                    for packet in packets:
                        async with send_lock:
                            await ws.send_bytes(packet)
                        packets_sent += 1
                        await asyncio.sleep(.055)
                await send('tts', state='stop')
                logger.info('xiaozhi completed request=%s opus_packets=%d', rid, packets_sent)
        except asyncio.CancelledError:
            if saved:
                # Keep already committed answers, only cancel unfinished generation.
                async with AsyncSessionLocal() as db:
                    turn = await db.get(VoiceTurn, rid)
                    if turn and turn.status != 'completed':
                        await set_turn(rid, status='cancelled', error='已停止')
            raise
        except Exception:
            logger.exception('xiaozhi turn failed request=%s', rid)
            if saved:
                async with AsyncSessionLocal() as db:
                    turn = await db.get(VoiceTurn, rid)
                    if turn and turn.status != 'completed':
                        await set_turn(rid, status='failed', error='语音或回答服务失败，请检查电脑日志')
            if playback_started:
                await send('tts',state='stop')
            if single_turn:
                await send('zhishiku_state', state='error', text='本轮处理失败，请重新唤醒。')
            else:
                await send('tts', state='start')
                await send('tts', state='sentence_start', text='本轮处理失败，已保存的文字可在智识库网页查看，请重试。')
                await send('tts', state='stop')
        finally:
            prefetch.close()

    async def submit():
        nonlocal task, listening, utterance, submitted
        if single_turn and submitted:
            return
        submitted = True
        listening = False
        pcm = bytes(utterance.data) if utterance else b''
        utterance = None
        if len(pcm) < 3200:
            if single_turn:
                await send('zhishiku_state', state='error', text='没有听清，请重新唤醒。')
            else:
                await send('stt', text='没有听清，请再说一次。')
            return
        if single_turn:
            await send('zhishiku_state', state='thinking')
        task = asyncio.create_task(answer(pcm))

    try:
        hello = await asyncio.wait_for(ws.receive_json(), 10)
        single_turn = hello.get('features', {}).get('zhishiku_single_turn') is True
        device_vad = hello.get('features', {}).get('zhishiku_device_vad') is True
        audio = hello.get('audio_params', {})
        if hello.get('type') != 'hello' or hello.get('version', 1) != 1 or audio.get('format') != 'opus' or audio.get('sample_rate') not in (16000, 24000, 48000) or audio.get('channels') != 1:
            await ws.close(code=1003, reason='需要v1单声道Opus音频')
            return
        decoder = OpusInput(audio['sample_rate'])
        await send('hello', transport='websocket', audio_params={'format': 'opus', 'sample_rate': 16000, 'channels': 1, 'frame_duration': 60})
        logger.info('xiaozhi connected protocol=v1 single_turn=%s device_vad=%s',single_turn,device_vad)
        while True:
            message = await asyncio.wait_for(ws.receive(), 150)
            if message['type'] == 'websocket.disconnect':
                break
            if message.get('bytes') is not None:
                if listening and utterance:
                    pcm = decoder.decode(message['bytes'])
                    try:
                        finished=utterance.feed(pcm)
                    except ValueError as error:
                        await cancel()
                        await send('zhishiku_state',state='error',text=str(error))
                        continue
                    if len(utterance.data)-last_vad_log>=96000:
                        last_vad_log=len(utterance.data)
                        logger.info('xiaozhi_vad bytes=%s frames=%s voiced_frames=%s spoken=%s silence_ms=%.0f',
                                    len(utterance.data),utterance.frames,utterance.voice_frames,utterance.spoken,utterance.silence/32)
                    if finished:
                        logger.info('xiaozhi endpoint=silence seconds=%.2f',len(utterance.data)/32000)
                        await submit()
                continue
            raw = message.get('text', '')
            if len(raw) > 16384:
                await ws.close(code=1009)
                break
            event = json.loads(raw)
            if event.get('type') == 'abort':
                await cancel()
                await send('tts', state='stop')
            elif event.get('type') == 'listen':
                if event.get('state') == 'start':
                    if single_turn and submitted:
                        # A duplicate start must never replay a submitted utterance.
                        continue
                    await cancel()
                    decoder = OpusInput(audio['sample_rate'])
                    # Device AFE can stick in SPEECH under ambient noise. An
                    # CPU Silero distinguishes speech from background noise;
                    # utterance duration alone never submits a question.
                    utterance = Utterance(robust_vad=device_vad, neural_vad=device_vad)
                    last_vad_log = 0
                    listening = True
                elif event.get('state') == 'stop' and listening:
                    await submit()
            # MCP capability announcements are intentionally not tool invocations.
    except (WebSocketDisconnect, TimeoutError):
        pass
    except Exception:
        logger.exception('xiaozhi websocket failed')
    finally:
        await cancel()
        connections.discard(identity)
        with suppress(Exception):
            await ws.close()
