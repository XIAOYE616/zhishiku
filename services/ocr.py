import io

import easyocr
import numpy as np
import torch
from PIL import Image, ImageOps


_reader = None


def get_ocr_reader() -> easyocr.Reader:
    global _reader

    if _reader is None:
        _reader = easyocr.Reader(
            ["ch_sim", "en"],
            gpu=torch.cuda.is_available(),
            verbose=False,
        )

    return _reader


def extract_text_from_image(content: bytes) -> str:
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
