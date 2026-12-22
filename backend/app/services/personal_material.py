"""个人材料预览。仅在内存解析，不写入知识库或用户文件目录。"""
from __future__ import annotations

import io
import re
import zipfile
from datetime import date
from pathlib import PureWindowsPath

from pydantic import ValidationError

from app.core.errors import AppError
from app.schemas.matter import MAX_EXCERPT, MaterialExcerpt, MaterialPreview
from app.services import ocr

MAX_BYTES = 10 * 1024 * 1024
_DATE = re.compile(r"(?<!\d)(\d{4})[年./-](\d{1,2})[月./-](\d{1,2})日?(?!\d)")
_NUM = r"\d{1,12}(?:,\d{3})*(?:\.\d{1,2})?"
_AMOUNT = re.compile(rf"(?<![\d.])(?:[￥¥]\s*{_NUM}\s*(?:万|亿)?元?|{_NUM}\s*(?:万|亿)?元)")
_OCR_FAILURE = "未能在本机识别图片文字，请确认已启用本地 OCR，或改用清晰图片或文本材料。"


def markers(text: str) -> tuple[list[str], list[str]]:
    """只提取原文中的候选项，不推算期限或合并金额。"""
    dates = {}
    for m in _DATE.finditer(text):
        try:
            date(*(int(n) for n in m.groups()))
        except ValueError:
            continue
        dates[m.group()] = None
    amounts = dict.fromkeys(m.group().strip() for m in _AMOUNT.finditer(text))
    return list(dates), list(amounts)


def _docx(data: bytes) -> str:
    from docx import Document

    buf = io.BytesIO(data)
    with zipfile.ZipFile(buf) as doc:
        if sum(entry.file_size for entry in doc.infolist()) > 50 * 1024 * 1024:
            raise AppError("文档解压后过大，请分段上传", 413)
    buf.seek(0)
    doc = Document(buf)
    lines = []
    for block in doc.iter_inner_content():
        if hasattr(block, "rows"):
            lines.extend(" | ".join(cell.text for cell in row.cells) for row in block.rows)
        else:
            lines.append(block.text)
    return "\n".join(lines)


def _pdf(data: bytes) -> tuple[str, bool]:
    import pdfplumber

    used_ocr = False
    text = ""
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            if len(text) > MAX_EXCERPT:
                break
            page_text = (page.extract_text() or "").strip()
            if not page_text and page.images:
                if page.width * page.height * (220 / 72) ** 2 > 24_000_000:
                    raise AppError("扫描页尺寸过大，请缩小后重新上传", 413)
                page_text = "\n".join(ocr.ocr_pdf_page(page))
                if not page_text.strip():
                    raise AppError(_OCR_FAILURE, 422)
                used_ocr = True
            if page_text:
                text += ("\n" if text else "") + page_text
    return text, used_ocr


def _image(data: bytes) -> str:
    from PIL import Image

    with Image.open(io.BytesIO(data), formats=["PNG", "JPEG"]) as image:
        if image.width * image.height > 24_000_000:
            raise AppError("图片尺寸过大，请缩小后重新上传", 413)
        image.verify()
    text = "\n".join(ocr.ocr_image(data))
    if not text.strip():
        raise AppError(_OCR_FAILURE, 422)
    return text


def preview(filename: str, data: bytes) -> MaterialPreview:
    if not data:
        raise AppError("材料为空", 400)
    if len(data) > MAX_BYTES:
        raise AppError("材料大小不能超过 10 MiB", 413)
    path = PureWindowsPath(filename)
    ext = path.suffix.lower()
    used_ocr = False
    try:
        if ext in {".txt", ".md"}:
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = data.decode("gb18030")
            if re.search(r"[\x00-\x08\x0e-\x1f]", text):
                raise AppError("请上传有效的纯文本材料", 422)
        elif ext == ".docx":
            text = _docx(data)
        elif ext == ".pdf":
            text, used_ocr = _pdf(data)
        elif ext in {".jpg", ".jpeg", ".png"}:
            text = _image(data)
            used_ocr = True
        else:
            raise AppError("仅支持 TXT、MD、PDF、DOCX、PNG 和 JPG/JPEG 材料", 415)
    except AppError:
        raise
    except Exception:
        raise AppError("材料解析失败，请检查文件格式、编码或加密状态", 422) from None
    text = text.strip()
    if not text:
        raise AppError("材料没有可识别的文字", 422)
    excerpt = text[:MAX_EXCERPT]
    dates, amounts = markers(excerpt)
    return MaterialPreview(
        title=path.name[:200], text=excerpt, dates=dates, amounts=amounts,
        ocr=used_ocr, truncated=len(text) > MAX_EXCERPT,
    )


def confirmed(title: str, payload: dict) -> dict:
    """用户可能删除或更正了部分文字，按确认稿重提取，避免把已删内容重新带入。"""
    if not title.strip():
        raise AppError("请填写材料名称", 400)
    try:
        excerpt = MaterialExcerpt.model_validate(payload)
    except ValidationError:
        raise AppError("请检查材料内容，文字应为 1 至 12000 字", 422) from None
    excerpt.dates, excerpt.amounts = markers(excerpt.text)
    return excerpt.model_dump()
