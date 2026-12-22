"""个人文书从模板详情到下载的离线验收，只使用合成数据。"""
from io import BytesIO
from unittest.mock import Mock

import pdfplumber
import pytest
from docx import Document

from app.api import templates_api
from app.services import export_file


PERSONAL = (
    "civil_complaint", "civil_defense", "labor_arbitration", "consumer_complaint",
    "divorce_agreement", "lease_supplement", "power_of_attorney", "evidence_list",
    "payment_notice",
)


def _required_fields(detail):
    # 从公开详情填写，避免绕过用户实际拿到的字段定义。选填项全部留空。
    return {
        f["key"]: f["example"].replace("示例", "测试")
        .replace("010-00000000", "010-00001234").replace("010-00000001", "010-00001235")
        for f in detail["fields"] if f["required"]
    }


def _read_word(response):
    assert response.status_code == 200, response.text
    assert "wordprocessingml.document" in response.headers["content-type"]
    assert "attachment" in response.headers["content-disposition"]
    assert "no-store" in response.headers["cache-control"]
    doc = Document(BytesIO(response.content))
    return "\n".join(p.text for p in doc.paragraphs)


@pytest.mark.parametrize("template", PERSONAL)
def test_blank_preview_and_confirmed_word(tool_client, monkeypatch, template):
    save = Mock()
    monkeypatch.setattr(templates_api, "save_record", save)
    url = f"/api/templates/{template}"
    detail = tool_client.get(url).json()
    assert detail["printable"] and detail["checklist"] and detail["references"]
    assert all(f["group"] for f in detail["fields"])

    blank = _read_word(tool_client.get(url + "/blank?format=docx"))
    assert detail["name"] in blank and "____" in blank
    fields = _required_fields(detail)
    assert fields and all(fields.values())
    preview = tool_client.post(url + "/preview", json={"fields": fields})
    assert preview.status_code == 200, preview.text
    out = preview.json()
    assert not out["missing_required"]
    assert detail["watermark"] in out["markdown"]

    printed = _read_word(tool_client.post(url + "/print", json={
        "fields": fields, "format": "docx", "confirmed": True,
    }))
    assert printed != blank and detail["name"] in printed
    assert "".join(printed.split()) == "".join(out["print_text"].split())
    for text in (blank, printed):
        assert not any(mark in text for mark in (
            "示例", "【待填写】", "{{", detail["watermark"], detail["disclaimer"],
        ))
    save.assert_not_called()


def test_only_explicit_save_writes_history(tool_client, monkeypatch):
    save = Mock()
    monkeypatch.setattr(templates_api, "save_record", save)
    url = "/api/templates/civil_complaint"
    body = {"fields": {"plaintiff_name": "测试甲", "unknown": "无关内容"}}
    draft = tool_client.post(url + "/preview", json=body).json()
    assert "court" in draft["missing_required"] and "【待填写】" in draft["markdown"]
    response = tool_client.post(url + "/print", json={**body, "format": "docx", "confirmed": True})
    assert response.status_code == 422
    save.assert_not_called()
    assert tool_client.post(url, json=body).status_code == 200
    save.assert_called_once()
    assert "测试甲" in str(save.call_args) and "无关内容" not in str(save.call_args)


def test_print_requires_confirmation_and_removal_of_examples(tool_client):
    url = "/api/templates/consumer_complaint"
    detail = tool_client.get(url).json()
    body = {"format": "docx", "fields": _required_fields(detail)}
    for confirmation in ({}, {"confirmed": False}, {"confirmed": "true"}):
        assert tool_client.post(url + "/print", json={**body, **confirmation}).status_code == 422
    examples = {f["key"]: f["example"] for f in detail["fields"]}
    res = tool_client.post(url + "/print", json={**body, "confirmed": True, "fields": examples})
    assert 400 <= res.status_code < 500


@pytest.mark.parametrize("template", ["lawyer_letter", "judgment_outline", "indictment_outline"])
def test_professional_drafts_cannot_be_printed(tool_client, template):
    url = f"/api/templates/{template}"
    assert 400 <= tool_client.get(url + "/blank?format=docx").status_code < 500
    response = tool_client.post(url + "/print", json={"fields": {}, "format": "docx", "confirmed": True})
    assert 400 <= response.status_code < 500


@pytest.mark.parametrize("key,value", [
    ("date", "2026-02-29"), ("plaintiff_birth", "1990年4月31日"),
    ("copies", "0"), ("copies", "1000"), ("plaintiff_phone", "12345"),
])
def test_print_checks_field_formats(tool_client, key, value):
    url = "/api/templates/civil_complaint"
    fields = _required_fields(tool_client.get(url).json())
    fields[key] = value
    response = tool_client.post(url + "/print", json={"fields": fields, "format": "docx", "confirmed": True})
    assert response.status_code in (400, 422)


@pytest.mark.skipif(not any(f.exists() for f in export_file._FONT_CANDIDATES), reason="需要本机中文字体")
def test_print_pdf_preserves_literal_text(tool_client):
    url = "/api/templates/civil_complaint"
    detail = tool_client.get(url).json()
    fields = _required_fields(detail)
    fields.update(facts="订单号 #123\n备注 **原样保留**", plaintiff_phone="010-00001234转12")
    response = tool_client.post(url + "/print", json={"fields": fields, "format": "pdf", "confirmed": True})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/pdf")
    with pdfplumber.open(BytesIO(response.content)) as pdf:
        text = "".join("".join(p.extract_text().split()) for p in pdf.pages)
    assert "#123" in text and "**原样保留**" in text
    assert detail["watermark"].replace(" ", "") not in text and "【待填写】" not in text


def test_long_print_keeps_optional_fields_out_and_signatures_together(tool_client):
    url = "/api/templates/civil_complaint"
    fields = _required_fields(tool_client.get(url).json())
    fields["facts"] = "\n".join(f"第{i}笔交易，凭证已附。" for i in range(100))
    fields["claims"] = "返还本金 | 第1笔\n**第二笔**"
    fields["unknown"] = "无关内容"
    body = {"fields": fields, "format": "docx", "confirmed": True}
    response = tool_client.post(url + "/print", json=body)
    text = _read_word(response)
    assert "第99笔交易" in text and fields["claims"] in text
    assert "证件号码" not in text and "代理人" not in text and "无关内容" not in text
    assert Document(BytesIO(response.content)).paragraphs[-2].paragraph_format.keep_with_next
    if any(f.exists() for f in export_file._FONT_CANDIDATES):
        response = tool_client.post(url + "/print", json={**body, "format": "pdf"})
        with pdfplumber.open(BytesIO(response.content)) as doc:
            assert len(doc.pages) > 1
            last = "".join(doc.pages[-1].extract_text().split())
            assert "起诉人（签名）" in last and fields["date"] in last

