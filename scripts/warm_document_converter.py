"""Download and verify local PP-StructureV3 models before enabling OCR conversion.

Run this once after dependency installation.  It deliberately performs model
downloads here rather than in the FastAPI process so normal application startup
never blocks on the network.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

from dotenv import load_dotenv


PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))
load_dotenv(PROJECT_DIR / ".env")

from services.pdf_to_word import (  # noqa: E402
    DOCUMENT_CONVERTER_MODEL_DIR,
    MODEL_READY_MARKER,
    convert_document_to_docx,
)


def _create_samples(directory: Path) -> tuple[Path, Path]:
    from PIL import Image, ImageDraw, ImageFont
    import fitz

    image_path = directory / "document_converter_smoke.png"
    image = Image.new("RGB", (1400, 900), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default()
    draw.text((100, 100), "PP-StructureV3 local smoke test", fill="black", font=font)
    draw.rectangle((100, 220, 1200, 640), outline="black", width=4)
    for x in (450, 800):
        draw.line((x, 220, x, 640), fill="black", width=3)
    for y in (360, 500):
        draw.line((100, y, 1200, y), fill="black", width=3)
    draw.text((130, 260), "Name", fill="black", font=font)
    draw.text((480, 260), "Value", fill="black", font=font)
    draw.text((830, 260), "Status", fill="black", font=font)
    image.save(image_path)

    pdf_path = directory / "document_converter_smoke.pdf"
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "PP Structure local PDF smoke test " * 8)
    pdf.save(pdf_path)
    pdf.close()
    return image_path, pdf_path


def main() -> None:
    os.environ["PADDLE_PDX_CACHE_HOME"] = str(DOCUMENT_CONVERTER_MODEL_DIR.resolve())
    os.environ.setdefault("PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT", "False")
    os.environ.setdefault("PADDLE_PDX_USE_PIR_TRT", "False")
    DOCUMENT_CONVERTER_MODEL_DIR.mkdir(parents=True, exist_ok=True)
    MODEL_READY_MARKER.unlink(missing_ok=True)

    try:
        import paddle
        from services.pdf_to_word import _install_modelscope_import_stub
        _install_modelscope_import_stub()
        from paddleocr import PPStructureV3

        compiled_with_cuda = paddle.is_compiled_with_cuda()
        requested_device = "gpu:0" if compiled_with_cuda else "cpu"
        print(f"Paddle {paddle.__version__}; device={requested_device}")
        print("正在初始化 PP-StructureV3；首次运行会下载本地模型缓存...")
        pipeline = PPStructureV3(
            lang="ch",
            device=requested_device,
            use_doc_orientation_classify=True,
            use_doc_unwarping=True,
            use_textline_orientation=True,
            use_table_recognition=True,
            use_formula_recognition=False,
            use_chart_recognition=False,
        )
        pipeline.close()

        # Conversion code requires the marker, which is only committed after both
        # image and PDF smoke tests produce valid DOCX files.
        MODEL_READY_MARKER.write_text("warming", encoding="utf-8")
        with tempfile.TemporaryDirectory(prefix="document_converter_smoke_") as raw:
            temporary = Path(raw)
            image_path, pdf_path = _create_samples(temporary)
            for source in (image_path, pdf_path):
                output = temporary / f"{source.stem}.docx"
                result = convert_document_to_docx(source, output)
                if not output.exists() or output.stat().st_size == 0:
                    raise RuntimeError(f"{source.name} 未生成有效 DOCX")
                print(f"通过: {source.name} -> {output.name}; {result.used_device}")
        MODEL_READY_MARKER.write_text(
            "PP-StructureV3 smoke test passed\n", encoding="utf-8"
        )
        print(f"预热完成，模型缓存: {DOCUMENT_CONVERTER_MODEL_DIR}")
    except Exception:
        MODEL_READY_MARKER.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    main()
