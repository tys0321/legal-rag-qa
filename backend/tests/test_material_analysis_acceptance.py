"""个人案件材料预览、确认、授权分析与删除。检索和云端模型由测试替代。"""
from io import BytesIO
import json
from unittest.mock import Mock

import pytest
from docx import Document
from fpdf import FPDF
from PIL import Image

from app.repositories import matters
from app.schemas.chat import SourceOut
from app.services import ocr
from .personal_case_http import CASES, client, create, draft, new_session

PRIVATE_SESSION = "未选会话内容甲"
PRIVATE_CASE = "未选案件摘要乙"
PRIVATE_FILE = "未选材料丙"
REVIEWED = "我只授权分析这段话：2026年3月1日，公司通知补发工资2600元。"
CONSENT = {"text": REVIEWED, "consent": True}
OTHER_USER = {"X-Test-User": "2"}
MAX_FILE = 10 * 1024 * 1024


@pytest.fixture
def path(client):
    body = draft(new_session(("user", PRIVATE_SESSION)))
    body["meta"]["summary"] = PRIVATE_CASE
    return f"{CASES}/{create(client, body)['id']}"


def upload(client, path, filename, content, **kwargs):
    return client.post(f"{path}/material-preview", files={"file": (filename, content)}, **kwargs)


def sample(ext):
    stream = BytesIO()
    if ext in {"txt", "md"}:
        return REVIEWED.encode()
    if ext == "docx":
        doc = Document()
        doc.add_paragraph(REVIEWED)
        doc.save(stream)
    elif ext == "pdf":
        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Helvetica", size=12)
        pdf.text(10, 20, "Payroll on 2026-03-01 showed an outstanding balance of 2600 yuan.")
        return bytes(pdf.output())
    else:
        Image.new("RGB", (300, 100), "white").save(stream, "PNG" if ext == "png" else "JPEG")
    return stream.getvalue()


@pytest.mark.parametrize("ext", ["txt", "md", "pdf", "docx", "png", "jpg", "jpeg"])
def test_preview_supported_formats_are_local_and_unsaved(client, path, monkeypatch, ext):
    read_image = Mock(return_value=[REVIEWED])
    monkeypatch.setattr(ocr, "ocr_image", read_image)
    name = f"材料.{ext}"
    response = upload(client, path, name, sample(ext))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["title"] == name and "2600" in body["text"]
    assert body["truncated"] is False
    assert body["ocr"] is (ext in {"png", "jpg", "jpeg"})
    if body["ocr"]:
        read_image.assert_called_once()
    if ext != "pdf":
        assert "2026年3月1日" in body["dates"] and "2600元" in body["amounts"]
    assert client.get(f"{path}/artifacts").json() == []


def test_upload_limits_are_inclusive_and_extract_only_visible_text(client, path):
    exact = "甲" * 12000
    first = upload(client, path, "原文.txt", exact.encode()).json()
    assert first["text"] == exact and first["truncated"] is False
    raw = exact.encode() + "2026年9月1日收到987元".encode()
    at_limit = raw.ljust(MAX_FILE, b"x")
    response = upload(client, path, "长文.txt", at_limit)
    assert response.status_code == 200
    body = response.json()
    assert body["text"] == exact and body["truncated"] is True
    assert not body["dates"] and not body["amounts"]
    assert upload(client, path, "过大.txt", at_limit + b"x").status_code in {400, 413, 422}
    assert client.get(f"{path}/artifacts").json() == []


@pytest.mark.parametrize(("name", "content"), [
    ("empty.txt", b""), ("other.csv", b"123"), ("broken.pdf", b"not a pdf"),
    ("broken.docx", b"not a docx"), ("broken.png", b"not an image"),
])
def test_invalid_upload_does_not_save_files(client, path, name, content):
    assert upload(client, path, name, content).status_code in {400, 415, 422}
    assert client.get(f"{path}/artifacts").json() == []


def save_material(client, path, text):
    response = client.post(f"{path}/artifacts", json={
        "kind": "evidence", "title": "已确认材料",
        "payload": {"text": text, "dates": ["旧日期"], "amounts": ["旧金额"]},
    })
    assert response.status_code == 200, response.text
    return response.json()


def test_evidence_saved_on_confirmation_recomputes_extracted_fields(client, path):
    original = upload(client, path, "例子.txt", REVIEWED.encode()).json()
    text = original["text"].replace("2600元", "3300元").replace("3月1日", "4月2日")
    item = save_material(client, path, text)
    assert item["kind"] == "evidence"
    payload = item["payload"]
    assert payload["text"] == text
    assert payload["amounts"] == ["3300元"] and payload["dates"] == ["2026年4月2日"]
    assert client.get(f"{path}/artifacts").json() == [item]
    url = f"{path}/artifacts/{item['id']}"
    assert client.delete(url, headers=OTHER_USER).status_code == 404
    assert client.delete(url).status_code == 200
    assert client.get(f"{path}/artifacts").json() == []


@pytest.mark.parametrize("route", ["extract", "extract-upload"])
def test_old_extraction_routes_do_not_analyze_personal_material(client, path, route):
    args = {"files": {"file": ("file.txt", REVIEWED.encode())}} if route.endswith("upload") else {
        "json": {"text": REVIEWED},
    }
    assert client.post(f"{path}/{route}", **args).status_code in {400, 403, 404, 422}
    assert client.get(f"{path}/artifacts").json() == []


def report(analysis="第一项[3]，第二项[1]，再参照[3]"):
    return json.dumps({"facts": "用户陈述", "gaps": "待核实", "analysis": analysis,
                       "actions": "核对原文"}, ensure_ascii=False)


@pytest.fixture
def services(monkeypatch):
    from app.services import personal_analysis
    monkeypatch.setattr(personal_analysis.settings, "rerank_mode", "heuristic")
    store = Mock()
    store.search.return_value = [
        {"id": str(i), "doc_id": str(i), "title": f"示范法{i}", "category": "法律",
         "article": "第一条", "text": f"示例材料正文{i}", "score": 0.85}
        for i in range(1, 4)
    ]
    model = Mock(return_value=report())
    monkeypatch.setattr(personal_analysis, "get_store", lambda: store)
    monkeypatch.setattr(personal_analysis, "chat", model)
    return store.search, model


def test_consent_sends_only_reviewed_text_and_saves_verifiable_report(client, path, services):
    save_material(client, path, PRIVATE_FILE)
    search, model = services
    response = client.post(f"{path}/analysis", json=CONSENT)
    assert response.status_code == 200, response.text
    search.assert_called_once()
    model.assert_called_once()
    for call in (search.call_args, model.call_args):
        assert REVIEWED in str(call)
        for private in (PRIVATE_SESSION, PRIVATE_CASE, PRIVATE_FILE):
            assert private not in str(call)
    assert "示例材料正文3" in str(model.call_args)
    item = response.json()
    assert item["kind"] == "opinion"
    payload = item["payload"]
    assert payload["risk_level"] == "L3"
    for field in ("facts", "gaps", "actions"):
        assert payload[field] == json.loads(report())[field]
    assert payload["analysis"] == "第一项[1]，第二项[2]，再参照[1]"
    assert [SourceOut.model_validate(s).id for s in payload["sources"]] == ["3", "1"]
    assert item in client.get(f"{path}/artifacts").json()
    url = f"{path}/artifacts/{item['id']}"
    assert client.delete(url, headers=OTHER_USER).status_code == 404
    assert client.delete(url).status_code == 200
    assert [a["kind"] for a in client.get(f"{path}/artifacts").json()] == ["evidence"]


@pytest.mark.parametrize("body", [
    {"text": REVIEWED}, {"text": REVIEWED, "consent": False},
    {"text": REVIEWED, "consent": "true"}, {"text": REVIEWED, "consent": 1},
    {"text": "  ", "consent": True}, {"text": "甲" * 12001, "consent": True},
    {"text": "我被刑事拘留，以下是我的详细情况。", "consent": True},
])
def test_no_external_call_for_unconfirmed_or_blocked_request(client, path, services, body):
    search, model = services
    assert client.post(f"{path}/analysis", json=body).status_code == 422
    search.assert_not_called()
    model.assert_not_called()
    assert client.get(f"{path}/artifacts").json() == []


def test_analysis_accepts_maximum_reviewed_text_length(client, path, services):
    text = "甲" * 11998 + "结束"
    assert client.post(f"{path}/analysis", json={"text": text, "consent": True}).status_code == 200
    assert text in str(services[1].call_args)


@pytest.mark.parametrize(("failure", "code"), [
    ("no-hits", 422), ("no-refs", 422), ("bad-refs", 422), ("incomplete", 502),
    ("model", 502), ("retrieval", 503), ("different-law", 422),
    ("excluded-hits", 422),
])
def test_analysis_failures_never_save_reports(client, path, services, failure, code):
    search, model = services
    if failure == "no-hits":
        search.return_value = []
    elif failure == "excluded-hits":
        uploaded, expired, case = search.return_value
        uploaded["category"] = "上传文档"
        expired["effective_status"] = "已废止"
        case["category"] = "裁判文书"
    elif failure == "no-refs":
        model.return_value = report("没有引用")
    elif failure == "bad-refs":
        model.return_value = report("引用无效[99]")
    elif failure == "different-law":
        model.return_value = report("引用《示范法1》第一条[3]")
    elif failure == "incomplete":
        model.return_value = '{"analysis":"意见[1]"}'
    elif failure == "model":
        model.side_effect = RuntimeError("模型不可用")
    else:
        search.side_effect = RuntimeError("检索不可用")
    response = client.post(f"{path}/analysis", json=CONSENT)
    assert response.status_code == code, response.text
    if failure in {"no-hits", "retrieval", "excluded-hits"}:
        model.assert_not_called()
    assert client.get(f"{path}/artifacts").json() == []


def test_analysis_and_upload_only_on_own_personal_case(client, path, services):
    search, model = services
    pro = matters.create_matter(1, title="专业案件", role_mode="lawyer")
    for target, headers in ((path, OTHER_USER), (f"{CASES}/{pro['id']}", {})):
        assert upload(client, target, "例子.txt", REVIEWED.encode(), headers=headers).status_code == 404
        assert client.post(f"{target}/analysis", json=CONSENT, headers=headers).status_code == 404
    search.assert_not_called()
    model.assert_not_called()
    assert client.get(f"{path}/artifacts").json() == []


def test_direct_opinion_submission_rejected_and_case_deletion_removes_material(client, path):
    body = {"kind": "opinion", "title": "未核实", "payload": {"analysis": "草稿"}}
    assert client.post(f"{path}/artifacts", json=body).status_code in {400, 403, 422}
    save_material(client, path, REVIEWED)
    assert client.delete(path).status_code == 200
    assert client.get(f"{path}/artifacts").status_code == 404
