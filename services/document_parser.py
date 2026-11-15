from io import BytesIO

from docx import Document
from pypdf import PdfReader

from services.ocr import extract_text_from_image


MAX_PDF_PAGES = 20      # 扫描 PDF 最多处理 20 页（OCR 太慢了）
MIN_PDF_TEXT_LENGTH = 50     # PDF 文字少于 50 个字符 → 认为是扫描件，走 OCR


def extract_text_from_docx(content: bytes) -> str:
    document = Document(BytesIO(content))

    parts = [
        paragraph.text.strip()
        for paragraph in document.paragraphs  # 遍历所有段落
        if paragraph.text.strip()           # 跳过空段落
    ]
#表的遍历
    for table in document.tables:
        for row in table.rows:
            cells = [
                cell.text.strip()
                for cell in row.cells
                if cell.text.strip()
            ]

            if cells:
                parts.append(" | ".join(cells))

    return "\n".join(parts)


def extract_text_from_pdf(content: bytes) -> str:
    reader = PdfReader(BytesIO(content))

    if reader.is_encrypted:
        raise ValueError("暂不支持加密 PDF")

    direct_text = "\n".join(
        page.extract_text() or ""  # 从每页提取文字，None 则用空字符串代替
        for page in reader.pages      # 遍历所有页
    ).strip()                       # 去掉首尾空行

    # 有可复制文字的普通 PDF，直接返回，不需要 OCR。
    if len(direct_text) >= MIN_PDF_TEXT_LENGTH:
        return direct_text

    return extract_text_from_scanned_pdf(content)


def extract_text_from_scanned_pdf(content: bytes) -> str:
    # TXT/DOCX and text PDFs do not depend on the native rasterizer DLL.
    import fitz
    pdf = fitz.open(
        stream=content,   # 直接从内存 bytes 打开，不需要文件路径
        filetype="pdf"     # 明确告诉 fitz 这是 PDF 格式
    )

    try:
        if pdf.page_count > MAX_PDF_PAGES:
            raise ValueError(
                f"扫描 PDF 最多支持 {MAX_PDF_PAGES} 页"
            )

        pages_text = []

        for page in pdf:  # 遍历每一页
            pixmap = page.get_pixmap(  # 把页面渲染成图片
                dpi=150,  # 清晰度：150 DPI
                alpha=False  # 不需要透明通道
            )

            page_text = extract_text_from_image(  # 调用 OCR 识别
                pixmap.tobytes("png")  # 把渲染结果导出为 PNG 字节
            )

            if page_text.strip():  # 有文字才保留
                pages_text.append(page_text)

        return "\n\n".join(pages_text)  # 页与页之间两个换行


    finally:
        pdf.close()
