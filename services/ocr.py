import io
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image, ImageOps


_reader = None


def get_ocr_reader():
    global _reader

    if _reader is None:
        # Plain TXT/DOCX/PDF parsing must not depend on a GPU OCR import.
        # Keep any optional runtime failure inside the task's failure handling.
        try:
            import torch
            import easyocr
        except (ImportError, OSError) as error:
            raise RuntimeError("OCR 运行库暂不可用，请检查 PyTorch/CUDA；普通文本资料仍可使用") from error
        _reader = easyocr.Reader(
            ["ch_sim", "en"],
            gpu=torch.cuda.is_available(),
            verbose=False,
        )

    return _reader


def _extract_local(content: bytes) -> str:
    image = ImageOps.exif_transpose(
        Image.open(io.BytesIO(content))
    ).convert("RGB")

    results = get_ocr_reader().readtext(
        np.array(image),
        detail=1,
        rotation_info=[90, 180, 270],
    )

    texts = []
    for _, text, confidence in results:
        text = text.strip()
        if text and confidence >= 0.3:
            texts.append(text)

    return "\n".join(texts)


def extract_text_from_image(content: bytes) -> str:
    """Isolate Torch/cuDNN from the ONNX embedding runtime in the worker."""
    env = os.environ.copy()
    # Embedding adds NVIDIA wheel DLL directories to PATH. Torch uses its own
    # matching libraries in a fresh process; do not inherit that search order.
    env["PATH"] = os.pathsep.join(part for part in env.get("PATH", "").split(os.pathsep)
                                  if "site-packages" not in part.lower() or "nvidia" not in part.lower())
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        result = subprocess.run([sys.executable, str(Path(__file__).resolve())], input=content,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                                timeout=180, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("图片识别超时，请缩小图片或稍后重试") from error
    if result.returncode:
        raise RuntimeError("OCR 识别失败，请检查模型和 PyTorch 运行库；正文资料不受影响")
    try:
        return json.loads(result.stdout.decode("utf-8"))["text"]
    except (ValueError, KeyError) as error:
        raise RuntimeError("OCR 返回了无效结果，请重试") from error


if __name__ == "__main__":
    from contextlib import redirect_stdout
    payload = sys.stdin.buffer.read()
    with redirect_stdout(sys.stderr):
        extracted = _extract_local(payload)
    sys.stdout.write(json.dumps({"text": extracted}, ensure_ascii=False))
