"""CPU short-utterance ASR and shared on-demand terminal speech."""
import asyncio
import io
import os
import re
import subprocess
import threading
import wave
import multiprocessing
import hashlib
import uuid
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from services.spoken_text import spoken_text

ROOT = Path(os.getenv('DEVICE_SPEECH_CACHE', 'D:/AI/models/zhishiku-terminal'))
ROOT.mkdir(parents=True, exist_ok=True)
os.environ.setdefault('MODELSCOPE_CACHE', str(ROOT / 'modelscope'))
_model = None
_mutex = threading.Lock()
_gate = asyncio.Semaphore(1)
_executor = None
_tts_gate = threading.BoundedSemaphore(2)


def voice_settings():
    return (os.getenv('DEVICE_TTS_PROVIDER', 'edge').lower(),
            os.getenv('DEVICE_TTS_VOICE', 'zh-CN-XiaoxiaoNeural'),
            os.getenv('DEVICE_TTS_RATE', '-5%'), os.getenv('DEVICE_TTS_PITCH', '-2Hz'))


def voice_name():
    provider, voice, _, _ = voice_settings()
    return 'Microsoft Huihui Desktop' if provider == 'windows' else voice


def _voice_fingerprint():
    return hashlib.sha256(repr(('plain-text-v1',voice_settings())).encode()).hexdigest()


def is_current_audio(target: Path):
    try:
        return target.is_file() and target.with_suffix('.voice').read_text(encoding='ascii') == _voice_fingerprint()
    except OSError:
        return False


def _cpu_worker_environment():
    # ONNX/Paddle add a different cuDNN version to the web process PATH.
    # A spawned CPU recognizer must not inherit those DLL search directories.
    os.environ['PATH'] = os.pathsep.join(part for part in os.environ.get('PATH','').split(os.pathsep)
                                       if 'site-packages\\nvidia\\' not in part.lower().replace('/','\\'))
    os.environ['CUDA_VISIBLE_DEVICES'] = ''


def _speech_executor():
    global _executor
    if _executor is None:
        _executor=ProcessPoolExecutor(max_workers=1,mp_context=multiprocessing.get_context('spawn'),initializer=_cpu_worker_environment)
    return _executor


def close_speech_worker():
    global _executor
    if _executor:
        _executor.shutdown(wait=True,cancel_futures=True)
        _executor=None


def model_path():
    return ROOT / 'SenseVoiceSmall'


def recognize(pcm: bytes, max_seconds: int = 20) -> str:
    import numpy as np
    global _model
    if not 3200 <= len(pcm) <= 32000*max_seconds or len(pcm) % 2:
        raise ValueError(f'录音为空、过短或超过安全上限{max_seconds}秒')
    samples = np.frombuffer(pcm, dtype='<i2').astype(np.float32) / 32768
    if np.sqrt(np.mean(samples ** 2)) < 0.002:
        raise ValueError('没有听到声音，请按住 K3 说话')
    with _mutex:
        if _model is None:
            if not (model_path() / 'config.yaml').exists():
                raise ValueError('语音模型未准备好，请在电脑运行 setup_terminal_speech.py')
            from funasr import AutoModel
            _model = AutoModel(model=str(model_path()), device='cpu', disable_update=True, hub='ms')
        result = _model.generate(input=samples, fs=16000, language='zh', use_itn=True, batch_size_s=20)
    text = re.sub(r'<\|[^|]*\|>', '', result[0].get('text', '') if result else '').strip()
    if not text:
        raise ValueError('未识别到文字，请重新录音')
    return text[:4000 if max_seconds>20 else 1000]


async def transcribe(pcm, max_seconds=20):
    global _executor
    # One persistent spawned CPU process isolates cuDNN and serializes inference.
    async with _gate:
        try:
            return await asyncio.get_running_loop().run_in_executor(_speech_executor(),recognize,pcm,max_seconds)
        except BrokenProcessPool:
            _executor.shutdown(wait=False,cancel_futures=True)
            _executor=None
            raise ValueError('语音识别进程已重置，请重新录音')


def _synthesize_windows(text: str, target: Path):
    script = Path(__file__).resolve().parents[1] / 'scripts' / 'terminal_tts.ps1'
    input_path = target.with_suffix('.txt')
    temporary = target.with_suffix('.partial.wav')
    input_path.write_text(text[:4000], encoding='utf-8-sig')
    try:
        # Inline fixed code is supported even where unsigned .ps1 files are disabled.
        # Paths travel via environment variables; user text is never shell code.
        code = script.read_text(encoding='utf-8').split('\n', 1)[1]
        env = dict(os.environ, ZHI_TTS_INPUT=str(input_path), ZHI_TTS_OUTPUT=str(temporary))
        code = '$InputPath=$env:ZHI_TTS_INPUT; $OutputPath=$env:ZHI_TTS_OUTPUT;\n' + code
        subprocess.run([os.path.join(os.environ['SystemRoot'], 'System32/WindowsPowerShell/v1.0/powershell.exe'),
                        '-NoProfile', '-Command', code], env=env,
                       check=True, timeout=90, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        with wave.open(str(temporary)) as audio:
            if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (16000, 1, 2):
                raise ValueError('播报音频格式不正确')
        os.replace(temporary, target)
    finally:
        input_path.unlink(missing_ok=True)
        temporary.unlink(missing_ok=True)


def _decode_speech(source: Path, target: Path):
    import av
    with av.open(str(source)) as container, wave.open(str(target), 'wb') as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        resampler = av.AudioResampler(format='s16', layout='mono', rate=16000)
        for frame in container.decode(audio=0):
            for converted in resampler.resample(frame):
                output.writeframes(bytes(converted.planes[0])[:converted.samples * 2])
        for converted in resampler.resample(None):
            output.writeframes(bytes(converted.planes[0])[:converted.samples * 2])


def synthesize(text: str, target: Path):
    """Return PCM WAV for both the HTTP player and ESP32 Opus encoder.

    An unavailable online voice reports failure rather than silently reverting
    to a different voice. Text results remain in the existing conversation.
    """
    text = spoken_text(text)
    if not text.strip():
        raise ValueError('播报文字为空')
    if not _tts_gate.acquire(timeout=2):
        raise ValueError('语音合成繁忙，请稍后重试')
    target = Path(target)
    unique = target.with_name(target.stem + '.' + uuid.uuid4().hex + '.tmp')
    compressed = unique.with_suffix('.mp3')
    temporary = unique.with_suffix('.wav')
    marker = unique.with_suffix('.voice')
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        provider, voice, rate, pitch = voice_settings()
        fingerprint = _voice_fingerprint()
        if provider == 'windows':
            _synthesize_windows(text, temporary)
        elif provider == 'edge':
            import edge_tts
            async def generate():
                await asyncio.wait_for(edge_tts.Communicate(text[:4000], voice, rate=rate, pitch=pitch).save(str(compressed)), timeout=80)
            asyncio.run(generate())
            _decode_speech(compressed, temporary)
        else:
            raise ValueError('语音合成服务配置无效')
        with wave.open(str(temporary), 'rb') as audio:
            if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (16000, 1, 2) or audio.getnframes() == 0:
                raise ValueError('播报音频格式不正确')
        marker.write_text(fingerprint, encoding='ascii')
        os.replace(temporary, target)
        os.replace(marker, target.with_suffix('.voice'))
    finally:
        compressed.unlink(missing_ok=True)
        temporary.unlink(missing_ok=True)
        marker.unlink(missing_ok=True)
        _tts_gate.release()
