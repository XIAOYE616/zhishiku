import tempfile
import unittest
from pathlib import Path

import fitz
from PIL import Image
from pypdf import PdfReader, PdfWriter

from services.pdf_to_word import (
    DOCUMENT_CONVERTER_MAX_FILE_SIZE,
    PDF_TO_WORD_DIR,
    PdfConversionError,
    convert_pdf_to_docx,
    inspect_conversion_upload,
    is_managed_conversion_file,
    remove_managed_conversion_file,
)


class PdfToWordTests(unittest.TestCase):
    def _create_pdf(self, path: Path, text: str = "") -> None:
        document = fitz.open()
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
        document.save(path)
        document.close()

    def test_converts_text_pdf_to_docx(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "source.pdf"
            output = root / "result.docx"
            self._create_pdf(source, "可复制文字 PDF 转 Word 验证内容。" * 8)

            convert_pdf_to_docx(source, output)

            self.assertTrue(output.exists())
            self.assertGreater(output.stat().st_size, 0)

    def test_rejects_scanned_pdf_without_extractable_text(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "scanned.pdf"
            self._create_pdf(source)

            with self.assertRaisesRegex(PdfConversionError, "扫描型 PDF"):
                convert_pdf_to_docx(source, root / "result.docx")

    def test_accepts_scanned_pdf_for_high_fidelity_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            source = Path(temporary_directory) / "scanned.pdf"
            self._create_pdf(source)

            inspection = inspect_conversion_upload(source.name, source.read_bytes())

            self.assertEqual(inspection.input_type, "pdf")
            self.assertTrue(inspection.is_scanned_pdf)
            self.assertEqual(inspection.page_count, 1)

    def test_accepts_valid_png_image(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            image_path = Path(temporary_directory) / "page.png"
            Image.new("RGB", (80, 40), "white").save(image_path)

            inspection = inspect_conversion_upload(image_path.name, image_path.read_bytes())

            self.assertEqual(inspection.input_type, "png")
            self.assertEqual(inspection.page_count, 1)

    def test_rejects_non_document_and_file_over_limit(self) -> None:
        with self.assertRaisesRegex(PdfConversionError, "仅支持 PDF"):
            inspect_conversion_upload("notes.txt", b"hello")
        with self.assertRaisesRegex(PdfConversionError, "不能超过"):
            inspect_conversion_upload("page.png", b"x" * (DOCUMENT_CONVERTER_MAX_FILE_SIZE + 1))

    def test_rejects_pdf_over_page_limit(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            source = Path(temporary_directory) / "many-pages.pdf"
            document = fitz.open()
            for _ in range(51):
                document.new_page()
            document.save(source)
            document.close()

            with self.assertRaisesRegex(PdfConversionError, "不能超过 50 页"):
                inspect_conversion_upload(source.name, source.read_bytes())

    def test_rejects_encrypted_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "source.pdf"
            encrypted = root / "encrypted.pdf"
            self._create_pdf(source, "可复制文字 PDF 加密校验内容。" * 8)
            reader = PdfReader(source)
            writer = PdfWriter()
            for page in reader.pages:
                writer.add_page(page)
            writer.encrypt("password")
            with encrypted.open("wb") as output:
                writer.write(output)

            with self.assertRaisesRegex(PdfConversionError, "加密 PDF"):
                convert_pdf_to_docx(encrypted, root / "result.docx")

    def test_only_removes_managed_conversion_files(self) -> None:
        managed = PDF_TO_WORD_DIR / "source" / "test-cleanup.pdf"
        managed.parent.mkdir(parents=True, exist_ok=True)
        managed.write_bytes(b"test")
        try:
            self.assertTrue(is_managed_conversion_file(managed))
            remove_managed_conversion_file(managed)
            self.assertFalse(managed.exists())
        finally:
            remove_managed_conversion_file(managed)


if __name__ == "__main__":
    unittest.main()
