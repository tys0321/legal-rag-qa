"""个人材料解析及初步分析服务。文件用内存合成，OCR、检索和模型全部替代。"""
from io import BytesIO
import json
from unittest.mock import Mock

from docx import Document
import pytest

from app.core.errors import AppError
from app.schemas.matter import AnalysisRequest
from app.services import personal_analysis as analysis, personal_material as materials


def test_docx_preserves_table_rows_and_only_valid_unique_candidates():
    stream = BytesIO()
    doc = Document()
    doc.add_paragraph("2026-02-30，2026-03-01 支付 1,200.30元。")
    table = doc.add_table(1, 2)
    table.cell(0, 0).text = "2026-03-01"
    table.cell(0, 1).text = "1,200.30元"
    doc.save(stream)
    result = materials.preview("folder/明细.docx", stream.getvalue())
    assert result.title == "明细.docx"
    assert "2026-03-01 | 1,200.30元" in result.text
    assert result.dates == ["2026-03-01"] and result.amounts == ["1,200.30元"]


def test_pdf_mixed_text_and_scan(monkeypatch):
    import pdfplumber

    text = Mock(images=[], width=300, height=300)
    text.extract_text.return_value = "第一页"
    scan = Mock(images=[{}], width=300, height=300)
    scan.extract_text.return_value = ""
    doc = Mock(pages=[text, scan])
    from contextlib import nullcontext
    monkeypatch.setattr(pdfplumber, "open", lambda _: nullcontext(doc))
    ocr = Mock(return_value=["第二页", "150元"])
    monkeypatch.setattr(materials.ocr, "ocr_pdf_page", ocr)
    result = materials.preview("扫描.pdf", b"data")
    ocr.assert_called_once_with(scan)
    assert result.ocr and result.text == "第一页\n第二页\n150元"
    ocr.return_value = []
    with pytest.raises(AppError, match="OCR"):
        materials.preview("扫描.pdf", b"data")


@pytest.mark.parametrize("payload", [
    {"text": "  "}, {"text": "甲" * 12001}, {"text": "示例", "ocr": "false"},
])
def test_invalid_confirmed_excerpt(payload):
    with pytest.raises(AppError):
        materials.confirmed("示例", payload)


def test_no_llm_rerank_and_no_upload_in_prompt(monkeypatch):
    from app.services import lexical_kb

    monkeypatch.setattr(analysis.settings, "rerank_mode", "llm")
    monkeypatch.setattr(analysis, "get_store", Mock(side_effect=AssertionError("云端重排不可用")))
    model = Mock()
    monkeypatch.setattr(analysis, "chat", model)
    monkeypatch.setattr(lexical_kb, "lexical_search", Mock(return_value=[
        {"title": "上传材料", "text": "秘密", "category": "上传文档"},
    ]))
    with pytest.raises(AppError, match="未检索到"):
        analysis.generate(AnalysisRequest(text="用户确认的内容", consent=True))
    model.assert_not_called()


@pytest.mark.parametrize("target", ["facts", "gaps", "actions"])
def test_citations_outside_analysis_never_saved(target):
    data = dict(facts="用户陈述", gaps="需补充", analysis="示例[1]", actions="核对")
    data[target] += "[1]"
    with pytest.raises(ValueError, match="引用位置"):
        analysis._parse_report(json.dumps(data), [])


def test_l2_general_response_only(monkeypatch):
    monkeypatch.setattr(analysis.settings, "risk_l2_amount_yuan", 500000)
    monkeypatch.setattr(analysis, "_legal_hits", lambda _: [
        dict(id="1", title="示范法", article="第一条", doc_id="a", category="法律", score=1, text="材料")
    ])
    model = Mock(return_value=json.dumps(dict(facts="用户陈述", gaps="核对", analysis="示例[1]", actions="核实")))
    monkeypatch.setattr(analysis, "chat", model)
    assert analysis.generate(AnalysisRequest(text="借款80万元", consent=True))["risk_level"] == "L2"
    assert "一般性科普" in model.call_args.args[0][0]["content"]


def test_only_public_law_or_matching_seed_is_used():
    law = {"title": "中华人民共和国劳动法", "doc_id": "法.md", "text": "第四十四条"}
    assert analysis._public_law(dict(law, category="未分类"))
    assert analysis._public_law(dict(law, category="eval_core"))
    assert not analysis._public_law(dict(law, category="未分类", text="私人材料"))
    assert not analysis._public_law(dict(law, category="法律", doc_id="a1b2c3d4_材料.pdf"))
    assert not analysis._public_law(dict(law, category="法律", id="lex:材料.md:1", text="私人材料"))
    assert not analysis._public_law(dict(law, category="个人材料"))
    assert not analysis._public_law(dict(law, category="上传文档"))
    assert not analysis._public_law(dict(law, category="法律", effective_status="已废止"))
