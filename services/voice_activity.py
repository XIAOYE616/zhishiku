"""CPU-only streaming Silero v6.2; recurrent state belongs to one recording."""
import os
from functools import lru_cache
from pathlib import Path

import numpy as np


@lru_cache(maxsize=1)
def _session():
    import onnxruntime as ort
    path = Path(os.environ.get('DEVICE_VAD_MODEL',
        'D:/AI/models/zhishiku-terminal/SileroVAD/silero_vad.onnx'))
    if not path.is_file():
        raise RuntimeError('人声检测模型缺失，请安装 SileroVAD 后重新启动硬件服务')
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    return ort.InferenceSession(str(path), options, providers=['CPUExecutionProvider'])


class NeuralVoiceActivity:
    frame_bytes = 1024  # 512 samples / 32 ms at 16 kHz

    def __init__(self):
        self.session = _session()
        self.state = np.zeros((2, 1, 128), dtype=np.float32)
        self.context = np.zeros((1, 64), dtype=np.float32)
        self.probability = 0.0

    def is_speech(self, pcm, rate):
        if rate != 16000 or len(pcm) != self.frame_bytes:
            raise ValueError('VAD requires 512 samples at 16 kHz')
        samples = np.frombuffer(pcm, dtype='<i2').astype(np.float32)[None, :] / 32768.0
        audio = np.concatenate((self.context, samples), axis=1)
        output, self.state = self.session.run(None, {
            'input': audio, 'state': self.state, 'sr': np.array(16000, dtype=np.int64)})
        self.context = audio[:, -64:].copy()
        self.probability = float(output[0, 0])
        return self.probability >= 0.5
