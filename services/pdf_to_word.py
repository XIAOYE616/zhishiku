"""Local high-fidelity PDF/image to DOCX conversion helpers."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import types
import zipfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Callable

from PIL import Image
from pypdf import PdfReader


PDF_TO_WORD_DIR = Path("uploads") / "pdf_to_word"
PDF_TO_WORD_SOURCE_DIR = PDF_TO_WORD_DIR / "source"
PDF_TO_WORD_RESULT_DIR = PDF_TO_WORD_DIR / "result"
PDF_TO_WORD_TEMP_DIR = PDF_TO_WORD_DIR / "temp"
DOCUMENT_CONVERTER_MODEL_DIR = Path(
    # Paddle Inference on Windows cannot reliably open static model files from
    # a non-ASCII project path. Keep the default cache in an ASCII-only path.
    os.getenv("DOCUMENT_CONVERTER_MODEL_DIR", "C:/ZhishikuModelCache")
)
DOCUMENT_CONVERTER_DEVICE = os.getenv("DOCUMENT_CONVERTER_DEVICE", "auto").lower()
DOCUMENT_CONVERTER_MAX_PAGES = int(os.getenv("DOCUMENT_CONVERTER_MAX_PAGES", "50"))
DOCUMENT_CONVERTER_MAX_FILE_SIZE_MB = int(
    os.getenv("DOCUMENT_CONVERTER_MAX_FILE_SIZE_MB", "50")
)
DOCUMENT_CONVERTER_MAX_FILE_SIZE = DOCUMENT_CONVERTER_MAX_FILE_SIZE_MB * 1024 * 1024
DOCUMENT_CONVERTER_GPU_WORKER_CONCURRENCY = int(
    os.getenv("DOCUMENT_CONVERTER_GPU_WORKER_CONCURRENCY", "1")
)
MODEL_READY_MARKER = DOCUMENT_CONVERTER_MODEL_DIR / ".pp_structure_v3_ready"
MIN_PDF_TEXT_LENGTH = 50
SUPPORTED_DOCUMENT_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}


class PdfConversionError(ValueError):
    """An expected conversion error that can be shown to the user."""


@dataclass(frozen=True)
class ConversionInput:
    input_type: str
    page_count: int
    is_scanned_pdf: bool = False
    extracted_text_length: int = 0


@dataclass(frozen=True)
class ConversionResult:
    conversion_mode: str
    quality_level: str
    quality_notes: str
    page_count: int
    used_device: str


def ensure_pdf_to_word_directories() -> None:
    for directory in (
        PDF_TO_WORD_SOURCE_DIR,
        PDF_TO_WORD_RESULT_DIR,
        PDF_TO_WORD_TEMP_DIR,
    ):
        directory.mkdir(parents=True, exist_ok=True)


def is_managed_conversion_file(path: Path) -> bool:
    try:
        path.resolve().relative_to(PDF_TO_WORD_DIR.resolve())
    except ValueError:
        return False
    return True


def remove_managed_conversion_file(path: str | Path | None) -> None:
    if not path:
        return
    candidate = Path(path)
    if is_managed_conversion_file(candidate) and candidate.exists():
        if candidate.is_dir():
            shutil.rmtree(candidate, ignore_errors=True)
        else:
            candidate.unlink()


def _validate_size(content: bytes) -> None:
    if not content:
        raise PdfConversionError("文件不能为空")
    if len(content) > DOCUMENT_CONVERTER_MAX_FILE_SIZE:
        raise PdfConversionError(
            f"文件不能超过 {DOCUMENT_CONVERTER_MAX_FILE_SIZE_MB}MB"
        )


def _read_pdf(reader: PdfReader) -> ConversionInput:
    if reader.is_encrypted:
        raise PdfConversionError("暂不支持加密 PDF")
    page_count = len(reader.pages)
    if page_count == 0:
        raise PdfConversionError("PDF 不包含可转换页面")
    if page_count > DOCUMENT_CONVERTER_MAX_PAGES:
        raise PdfConversionError(
            f"PDF 不能超过 {DOCUMENT_CONVERTER_MAX_PAGES} 页"
        )
    try:
        direct_text = "\n".join(page.extract_text() or "" for page in reader.pages).strip()
    except Exception as error:
        raise PdfConversionError("无法读取 PDF 文字内容，请检查文件是否损坏") from error
    return ConversionInput(
        input_type="pdf",
        page_count=page_count,
        is_scanned_pdf=len(direct_text) < MIN_PDF_TEXT_LENGTH,
        extracted_text_length=len(direct_text),
    )


def inspect_conversion_upload(filename: str, content: bytes) -> ConversionInput:
    """Validate upload bytes before persisting them to the task source directory."""
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_DOCUMENT_EXTENSIONS:
        raise PdfConversionError("仅支持 PDF、JPG、JPEG、PNG 文件转为 Word")
    _validate_size(content)
    if suffix == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise PdfConversionError("上传文件不是有效的 PDF")
        try:
            return _read_pdf(PdfReader(BytesIO(content)))
        except PdfConversionError:
            raise
        except Exception as error:
            raise PdfConversionError("无法读取 PDF 文件") from error

    try:
        with Image.open(BytesIO(content)) as image:
            image.verify()
    except Exception as error:
        raise PdfConversionError("上传文件不是有效的 JPG 或 PNG 图片") from error
    return ConversionInput(input_type="png" if suffix == ".png" else "image", page_count=1)


def inspect_conversion_file(source_path: str | Path) -> ConversionInput:
    source = Path(source_path)
    if not source.exists():
        raise PdfConversionError("待转换文件已不存在")
    try:
        content = source.read_bytes()
    except OSError as error:
        raise PdfConversionError("无法读取待转换文件") from error
    return inspect_conversion_upload(source.name, content)


def _assert_valid_docx(result: Path) -> None:
    if not result.exists() or result.stat().st_size == 0:
        raise PdfConversionError("未生成有效 Word 文件")
    try:
        with zipfile.ZipFile(result) as archive:
            if "word/document.xml" not in archive.namelist():
                raise PdfConversionError("生成的 Word 文件无效")
    except zipfile.BadZipFile as error:
        raise PdfConversionError("生成的 Word 文件无效") from error


def _pdf2docx_quality_is_acceptable(result: Path) -> bool:
    try:
        from docx import Document

        document = Document(result)
        text_length = sum(len(paragraph.text.strip()) for paragraph in document.paragraphs)
        return text_length > 0 or bool(document.tables) or bool(document.inline_shapes)
    except Exception:
        return False


def _convert_with_pdf2docx(source: Path, result: Path) -> None:
    try:
        from pdf2docx import Converter
    except ImportError as error:
        raise PdfConversionError("PDF 转 Word 组件未安装，请联系管理员") from error
    converter = Converter(str(source))
    try:
        converter.convert(str(result), start=0, end=None)
    except Exception as error:
        raise PdfConversionError("电子 PDF 版式转换失败") from error
    finally:
        converter.close()
    _assert_valid_docx(result)


def convert_pdf_to_docx(source_path: str | Path, result_path: str | Path) -> None:
    """Compatibility API for the original text-PDF-only converter."""
    source = Path(source_path)
    inspection = inspect_conversion_file(source)
    if inspection.input_type != "pdf":
        raise PdfConversionError("仅支持 PDF 文件")
    if inspection.is_scanned_pdf:
        raise PdfConversionError("扫描型 PDF 请使用高保真转 Word")
    _convert_with_pdf2docx(source, Path(result_path))


def _resolve_paddle_device() -> tuple[str, str]:
    if DOCUMENT_CONVERTER_DEVICE not in {"auto", "cpu", "gpu", "gpu:0"}:
        raise PdfConversionError("DOCUMENT_CONVERTER_DEVICE 仅支持 auto、cpu 或 gpu:0")
    if DOCUMENT_CONVERTER_DEVICE == "cpu":
        return "cpu", "CPU"
    try:
        import paddle

        gpu_available = paddle.is_compiled_with_cuda()
    except Exception:
        gpu_available = False
    if DOCUMENT_CONVERTER_DEVICE in {"gpu", "gpu:0"} and not gpu_available:
        return "cpu", "CPU（GPU 不可用，已降级）"
    if DOCUMENT_CONVERTER_DEVICE == "auto" and not gpu_available:
        return "cpu", "CPU（GPU 不可用，已降级）"
    return "gpu:0", "GPU"


def _install_modelscope_import_stub() -> None:
    """Keep PaddleOCR's HuggingFace path from importing Torch via ModelScope.

    PaddleOCR imports ``paddlex.inference.utils.official_models`` at module load,
    and that module imports ModelScope even when the configured source is
    HuggingFace. ModelScope imports PyTorch, whose CUDA 12.8 DLLs conflict with
    Paddle's CUDA 12.6 DLLs in one Windows process. The HuggingFace path never
    needs ModelScope, so a narrow import stub is sufficient and keeps this worker
    Paddle-only.
    """
    if "modelscope" in sys.modules:
        return
    module = types.ModuleType("modelscope")
    module.__path__ = []
    module.snapshot_download = lambda *args, **kwargs: (_ for _ in ()).throw(
        RuntimeError("ModelScope source is disabled in the document converter")
    )
    hub = types.ModuleType("modelscope.hub")
    hub.__path__ = []
    errors = types.ModuleType("modelscope.hub.errors")
    module.hub = hub
    hub.errors = errors
    sys.modules.update(
        {
            "modelscope": module,
            "modelscope.hub": hub,
            "modelscope.hub.errors": errors,
        }
    )


def _assert_structure_model_is_ready() -> None:
    if not MODEL_READY_MARKER.is_file():
        raise PdfConversionError(
            "本地高保真识别模型尚未预热。请由管理员运行 "
            "python scripts/warm_document_converter.py 后重试"
        )


def _convert_with_pp_structure(
    source: Path,
    result: Path,
    inspection: ConversionInput,
) -> ConversionResult:
    """Run PP-StructureV3 and emit an editable DOCX including native tables."""
    ensure_pdf_to_word_directories()
    _assert_structure_model_is_ready()
    os.environ["PADDLE_PDX_CACHE_HOME"] = str(DOCUMENT_CONVERTER_MODEL_DIR.resolve())
    # The CPU Paddle 3.3 runtime bundled for Windows cannot execute some PIR
    # oneDNN attributes used by PP-Structure models. Use the classic CPU runner
    # until a compatible Paddle build is installed.
    os.environ.setdefault("PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT", "False")
    os.environ.setdefault("PADDLE_PDX_USE_PIR_TRT", "False")
    device, used_device = _resolve_paddle_device()
    try:
        _install_modelscope_import_stub()
        from paddleocr import PPStructureV3
        from paddlex.inference.common.result.converter import WordConverter, save_images
    except Exception as error:
        raise PdfConversionError(
            "本地高保真识别组件无法加载。请运行预热脚本检查 PaddleOCR、CUDA 与系统运行库"
        ) from error

    pipeline = None
    try:
        pipeline = PPStructureV3(
            lang="ch",
            device=device,
            use_doc_orientation_classify=True,
            use_doc_unwarping=True,
            use_textline_orientation=True,
            use_table_recognition=True,
            use_formula_recognition=False,
            use_chart_recognition=False,
            format_block_content=False,
        )
        page_results = pipeline.predict(str(source))
        if not page_results:
            raise PdfConversionError("未识别到可转换的文档内容")

        word_blocks: list[dict] = []
        images: list[dict] = []
        original_width = 500
        original_height = 0
        has_complex_region = False
        has_table = False
        for result_item in page_results:
            word_data = result_item.word
            word_blocks.extend(word_data["word_blocks"])
            images.extend(word_data["images"])
            original_width = max(original_width, word_data.get("original_image_width", 500))
            original_height = max(original_height, word_data.get("original_image_height", 0))
            for block in word_data["word_blocks"]:
                has_table = has_table or block.get("type") == "table"
                has_complex_region = has_complex_region or block.get("type") in {
                    "chart", "formula", "image"
                }

        if not word_blocks:
            raise PdfConversionError("未识别到可编辑文字或表格")
        with tempfile.TemporaryDirectory(dir=PDF_TO_WORD_TEMP_DIR) as temporary_directory:
            temp_dir = Path(temporary_directory)
            abs_image_paths = save_images(images, temp_dir)
            document = WordConverter.convert(
                word_blocks,
                abs_image_paths=abs_image_paths,
                original_image_width=original_width,
                original_image_height=original_height,
            )
            document.save(str(result))
        _assert_valid_docx(result)
    except PdfConversionError:
        raise
    except Exception as error:
        raise PdfConversionError(
            "高保真版面识别失败，请检查模型预热状态、文件清晰度或稍后重试"
        ) from error
    finally:
        if pipeline is not None:
            try:
                pipeline.close()
            except Exception:
                pass

    notes = "已通过 PP-StructureV3 本地识别生成可编辑文字"
    if has_table:
        notes += "，检测到的表格已输出为 Word 表格"
    if has_complex_region:
        notes += "；图片、图表或复杂公式按图片保留，属于局部保真"
    return ConversionResult(
        conversion_mode="pp_structure_v3",
        quality_level="partial_fidelity" if has_complex_region else "high_fidelity",
        quality_notes=notes,
        page_count=inspection.page_count,
        used_device=used_device,
    )


def convert_document_to_docx(
    source_path: str | Path,
    result_path: str | Path,
    progress_callback: Callable[[str, int], None] | None = None,
) -> ConversionResult:
    """Convert PDF/JPG/JPEG/PNG locally, preferring editable electronic PDFs."""
    source = Path(source_path)
    result = Path(result_path)
    ensure_pdf_to_word_directories()
    inspection = inspect_conversion_file(source)
    result.parent.mkdir(parents=True, exist_ok=True)

    if inspection.input_type == "pdf" and not inspection.is_scanned_pdf:
        if progress_callback:
            progress_callback("converting", 35)
        try:
            _convert_with_pdf2docx(source, result)
            if _pdf2docx_quality_is_acceptable(result):
                return ConversionResult(
                    conversion_mode="pdf2docx",
                    quality_level="high_fidelity",
                    quality_notes="电子 PDF 已优先按可编辑版式转换；文字和常规表格可继续编辑",
                    page_count=inspection.page_count,
                    used_device="CPU",
                )
            remove_managed_conversion_file(result)
        except PdfConversionError:
            remove_managed_conversion_file(result)

    if progress_callback:
        progress_callback("layout_recognition", 55)
    return _convert_with_pp_structure(source, result, inspection)
