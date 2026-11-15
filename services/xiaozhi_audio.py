"""Bounded raw Opus packet conversion for XiaoZhi protocol v1."""
import io
import struct
import wave
from fractions import Fraction

import av
import numpy as np


class OpusInput:
    def __init__(self, rate=16000):
        self.decoder = av.CodecContext.create('opus', 'r')
        self.decoder.extradata = b'OpusHead' + struct.pack('<BBHIhB', 1, 1, 0, rate, 0, 0)
        self.resampler = av.AudioResampler(format='s16', layout='mono', rate=16000)

    def decode(self, packet):
        if not 1 <= len(packet) <= 1500:
            raise ValueError('音频包长度无效')
        output = bytearray()
        for frame in self.decoder.decode(av.Packet(packet)):
            for converted in self.resampler.resample(frame):
                output.extend(converted.to_ndarray().astype('<i2', copy=False).tobytes())
        return bytes(output)


def encode_pcm(pcm):
    """Encode 16 kHz mono s16 PCM into 60 ms raw packets, not an Ogg file."""
    encoder = av.CodecContext.create('libopus', 'w')
    encoder.sample_rate = 16000
    encoder.layout = 'mono'
    encoder.format = 's16'
    encoder.bit_rate = 24000
    encoder.time_base = Fraction(1, 16000)
    encoder.options = {'frame_duration': '60', 'application': 'voip'}
    encoder.open()
    packets = []
    step = 960 * 2
    for offset in range(0, len(pcm), step):
        chunk = pcm[offset:offset+step].ljust(step, b'\0')
        frame = av.AudioFrame.from_ndarray(np.frombuffer(chunk, dtype='<i2').reshape(1, -1), format='s16', layout='mono')
        frame.sample_rate = 16000
        frame.pts = offset // 2
        frame.time_base = Fraction(1, 16000)
        packets.extend(bytes(packet) for packet in encoder.encode(frame))
    packets.extend(bytes(packet) for packet in encoder.encode(None))
    return packets


def encode_wav(path):
    with wave.open(str(path), 'rb') as audio:
        if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (16000, 1, 2):
            raise ValueError('播报音频格式错误')
        return encode_pcm(audio.readframes(audio.getnframes()))


class Utterance:
    """Stop on natural silence, with a separate bounded-memory safety limit."""
    MAX_SECONDS = 120

    def __init__(self, stop_on_silence=True, robust_vad=False, neural_vad=False):
        self.data = bytearray()
        self.spoken = False
        self.silence = 0
        self.stop_on_silence = stop_on_silence
        self.robust_vad = robust_vad
        self.voice_frames = 0
        self.frames = 0
        self.pending = bytearray()
        self._consecutive_voice = 0
        self.neural_vad = neural_vad
        self.frame_bytes = 1024 if neural_vad else 960
        if neural_vad:
            from services.voice_activity import NeuralVoiceActivity
            self.vad = NeuralVoiceActivity()
        elif robust_vad:
            import webrtcvad
            self.vad = webrtcvad.Vad(3)

    def feed(self, pcm):
        if len(self.data) + len(pcm) > 32000*self.MAX_SECONDS:
            raise ValueError('录音超过120秒安全上限，请分段提问；本轮未提交')
        self.data.extend(pcm)
        if self.robust_vad or self.neural_vad:
            # 30 ms WebRTC / 32 ms neural frames. Packet boundaries need not
            # align, so retain the incomplete frame for the next feed.
            self.pending.extend(pcm)
            while len(self.pending)>=self.frame_bytes:
                frame=bytes(self.pending[:self.frame_bytes]);del self.pending[:self.frame_bytes]
                self.frames+=1
                if self.vad.is_speech(frame,16000):
                    self.voice_frames+=1
                    self._consecutive_voice+=1
                    if self._consecutive_voice>=6:self.spoken=True
                    # A single click / brief VAD spike must not restart the
                    # entire trailing pause. Sustained speech still resets it.
                    if not self.neural_vad or self._consecutive_voice >= 3:
                        self.silence=0
                else:
                    self._consecutive_voice=0
                    self.silence+=self.frame_bytes
                pause = 1.28 if self.neural_vad else 1.5
                if self.stop_on_silence and self.spoken and self.silence>=32000*pause:
                    return True
            if not self.spoken and len(self.data)>=32000*8:
                raise ValueError('没有检测到清晰人声，请靠近麦克风重新唤醒')
            return False
        samples = np.frombuffer(pcm, dtype='<i2').astype(np.float32)
        voice = bool(samples.size and np.sqrt(np.mean(samples ** 2)) > 180)
        if voice:
            self.spoken = True
            self.silence = 0
        else:
            self.silence += len(pcm)
        return self.stop_on_silence and self.spoken and self.silence >= 16000 * 2 * 1.2
