"""在内存中回读 Word 段落和 PDF 字符位置，检查中文排版及内容保留。"""
from io import BytesIO

import pdfplumber
import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

from app.core.errors import AppError
from app.services import export_file, templates


def test_word_draft_uses_one_title_readable_type_and_real_borders():
    result = templates.fill_template("civil_complaint", {
        "plaintiff_name": "示例甲", "claims": "核对款项\n补充资料", "facts": "原始单号 #123",
    })
    doc = Document(BytesIO(export_file.to_docx(result["name"], result["markdown"])))
    paragraphs = doc.paragraphs
    text = "\n".join(p.text for p in paragraphs)
    assert text.count("民事起诉状") == 1
    assert "核对款项\n补充资料" in text and "原始单号 #123" in text
    assert not any(token in text for token in ("**", "> ", "---"))
    assert paragraphs[0].style.paragraph_format.alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert paragraphs[1].text == result["watermark"] and "w:left" in paragraphs[1]._p.xml
    assert paragraphs[-1].text == result["disclaimer"] and "w:top" in paragraphs[-1]._p.xml
    assert paragraphs[2].runs[0].bold and "示例甲" in paragraphs[2].text
    section = next(p for p in paragraphs if p.text == "诉讼请求：")
    assert section.style.paragraph_format.keep_with_next
    assert section.style.font.size > paragraphs[2].style.font.size
    assert paragraphs[2].style.element.rPr.rFonts.get(qn("w:eastAsia")) == "宋体"


def test_professional_heading_and_masked_numbers_survive():
    source = "# 示范法院\n# 民事判决书\n## 事实\n手机号 138****1234 和 186****4321\n#123\n>50元\n# 民事判决书"
    doc = Document(BytesIO(export_file.to_docx("民事判决书", source)))
    assert [p.text for p in doc.paragraphs] == [
        "民事判决书", "示范法院", "民事判决书", "事实",
        "手机号 138****1234 和 186****4321", "#123", ">50元", "民事判决书",
    ]


def test_prefixed_warning_does_not_duplicate_title():
    source = "> 草稿，待核实\n\n# **文书**\n\n### 附件\n>" + " 十万元"
    doc = Document(BytesIO(export_file.to_docx("文书", source)))
    assert [p.text for p in doc.paragraphs] == ["文书", "草稿，待核实", "附件", "十万元"]


def test_word_invalid_control_characters_are_rejected():
    with pytest.raises(AppError) as exc:
        export_file.to_docx("申请书", "文字\x01")
    assert exc.value.status_code == 422


@pytest.mark.skipif(not any(f.exists() for f in export_file._FONT_CANDIDATES), reason="需要本机中文字体")
def test_pdf_watermark_unicode_wrap_and_spacing():
    result = templates.fill_template("labor_arbitration")
    data = export_file.to_pdf(result["name"], result["markdown"])
    with pdfplumber.open(BytesIO(data)) as pdf:
        lines = [line for page in pdf.pages for line in page.extract_text_lines()]
        text = "\n".join(line["text"] for line in lines)
        assert text.count(result["name"]) == 1 and result["watermark"] in text
        assert "---" not in text and "> " not in text
        assert result["disclaimer"] in text.replace("\n", "")
        assert all(line["text"][0] not in "。，；、】" for line in lines)
        first = next(line for line in lines if line["text"].startswith("本文件由"))
        chars = first["chars"]
        start = next(c["x0"] for c in chars if c["text"] == "A")
        end = next(c["x1"] for c in chars if c["text"] == "由")
        assert 0 < start - end < 8
