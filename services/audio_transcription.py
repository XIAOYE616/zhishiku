"""本地音频转写、说话人区分和情绪标签。

模型组合：
- SenseVoiceSmall：中文语音识别、情绪/语气标签和音频事件标签
- FSMN-VAD：检测语音片段，减少静音对识别的影响
- CAM++：为不同说话人生成区分标签

模型均按第一次处理音频时加载，不在 FastAPI 启动时预热。
"""

import re
from pathlib import Path


_audio_model = None
_EMOTION_TAGS = {
    "NEUTRAL",
    "HAPPY",
    "SAD",
    "ANGRY",
    "FEARFUL",
    "DISGUSTED",
    "SURPRISED",
    "CONTENTS",
}


def get_audio_model():
    """按需加载 FunASR 模型，优先使用 CUDA，没有 CUDA 时回退 CPU。"""
    global _audio_model

    if _audio_model is None:
        try:
            import torch
            from funasr import AutoModel
        except ImportError as error:
            raise RuntimeError(
                "语音功能依赖未安装，请执行 pip install funasr modelscope torchaudio。"
            ) from error

        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        _audio_model = AutoModel(
            model="iic/SenseVoiceSmall",
            vad_model="fsmn-vad",
            vad_kwargs={"max_single_segment_time": 30000},
            spk_model="cam++",
            device=device,
            hub="ms",
        )

    return _audio_model


def _clean_emotion_text(text: str) -> tuple[str, str | None]:
    """提取 SenseVoice 输出中的情绪标签，并移除模型控制标记。"""
    tags = re.findall(r"<\|([^|]+)\|>", text)
    emotion = next(
        (tag.lower() for tag in tags if tag.upper() in _EMOTION_TAGS),
        None,
    )
    clean_text = re.sub(r"<\|[^>]+\|>", "", text).strip()
    return clean_text, emotion


def _format_segment(segment: dict, fallback_index: int) -> str:
    raw_text = str(segment.get("text") or segment.get("sentence") or "").strip()
    text, emotion = _clean_emotion_text(raw_text)
    if not text:
        return ""

    speaker = segment.get("spk")
    if speaker is None:
        speaker = segment.get("speaker")
    if speaker is None:
        speaker = fallback_index

    # CAM++ 通常从 0 开始编号，展示时从 1 开始更符合用户习惯。
    if isinstance(speaker, int):
        speaker = speaker + 1
    speaker_label = f"说话人 {speaker}"
    emotion_label = f"，语气：{emotion}" if emotion else ""
    return f"[{speaker_label}{emotion_label}] {text}"


def transcribe_audio(audio_path: str | Path) -> str:
    """转写音频并输出带说话人、情绪标签的可检索文本。"""
    path = Path(audio_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"音频文件不存在：{path}")

    results = get_audio_model().generate(
        input=str(path),
        cache={},
        language="auto",
        use_itn=True,
        batch_size_s=60,
        merge_vad=True,
        merge_length_s=15,
        output_timestamp=True,
    )

    segments: list[str] = []
    fallback_index = 1
    for result in results or []:
        # 开启 VAD/说话人识别时，FunASR 通常把真实分段放在 sentence_info。
        sentence_info = result.get("sentence_info") if isinstance(result, dict) else None
        source_segments = sentence_info if isinstance(sentence_info, list) else [result]

        for segment in source_segments:
            if isinstance(segment, dict):
                formatted = _format_segment(segment, fallback_index)
            else:
                text, emotion = _clean_emotion_text(str(segment))
                emotion_label = f"，语气：{emotion}" if emotion else ""
                formatted = f"[说话人 {fallback_index}{emotion_label}] {text}" if text else ""
            if formatted:
                segments.append(formatted)
                fallback_index += 1

    if not segments:
        raise RuntimeError("音频中没有识别到可用语音内容")

    return "\n".join(segments)
