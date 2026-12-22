"""个人案件助手及草稿保存。内存数据库，测试日期固定，不调用检索或模型。"""
from datetime import date

import pytest

from app.core.errors import AppError
from app.repositories import matters
from app.services import case_guidance, templates
from .personal_case_http import CASES, client, create, draft, new_session


@pytest.fixture
def case(client):
    return create(client, draft(new_session(("user", "虚构咨询"))))


def test_across_new_year_includes_day_seven_and_keeps_original_indexes(monkeypatch):
    monkeypatch.setattr(case_guidance, "local_today", lambda: date(2026, 12, 31))
    meta = {
        "todos": [
            {"label": "明年稍后", "due_date": "2027-01-08"},
            {"label": "已完成", "done": True, "due_date": "2026-12-01"},
            {"label": "未定日期"},
            {"label": "正好一周", "due_date": "2027-01-07"},
            {"label": "今天安排", "due_date": "2026-12-31"},
            {"label": "需要检查", "due_date": "2026-12-30"},
        ],
        "materials": [{"label": "已备好", "done": True}, {"label": "待勾选"}],
        "events": [{"day": "2026-12-01", "label": "事件日期不转为待办"}],
    }
    result = case_guidance.build({"meta": meta}, [])
    assert result.pending_todos == 5 and result.missing_materials == 1
    assert [(i.kind, i.index, i.priority) for i in result.items] == [
        ("todo", 5, "overdue"), ("todo", 4, "today"), ("todo", 3, "upcoming"),
        ("material", 1, "normal"), ("todo", 0, "normal"), ("todo", 2, "normal"),
    ]
    assert not result.items[-1].due_date


def test_legacy_invalid_data_is_ignored_without_copying_private_excerpts():
    case = {"meta": {"todos": [None, {"label": "核对原件"}], "materials": "旧清单"}}
    data = [
        {"kind": "evidence", "payload": {"text": 123}},
        {"kind": "evidence", "payload": {"text": "私有内容", "ocr": True, "truncated": True}},
    ]
    guidance = case_guidance.build(case, data)
    assert guidance.evidence_count == 1 and guidance.pending_todos == 1
    assert "私有内容" not in guidance.model_dump_json()
    evidence, todo = guidance.items
    assert evidence.index is None and "识别" in evidence.detail and "截断" in evidence.detail
    assert todo.index == 1


def test_only_verified_route_and_shape_can_feed_review(client, case):
    payload = {
        "facts": "仅在完整报告中出现", "gaps": "需询问原因", "analysis": "虚构内容[1]",
        "actions": "核对记录", "risk_level": "L3",
        "sources": [dict(id="x", doc_id="x", category="法律", title="示例", text="原文", score=1)],
    }
    endpoint = f"{CASES}/{case['id']}"
    title = "案件初步分析"
    valid = matters.add_artifact(1, case["id"], kind="opinion", title=title, payload=payload)
    for name, ref, extra in [
        ("用户备注", None, {}), (title, 8, {}), (title, None, {"sources": [{}]}),
        (title, None, {"risk_level": "L1"}), (title, None, {"actions": " "}),
    ]:
        matters.add_artifact(1, case["id"], kind="opinion", title=name,
                             ref_record_id=ref, payload={**payload, **extra})
    result = client.get(endpoint + "/guidance").json()
    review = result["report_review"]
    assert review["artifact_id"] == valid["id"] and "人工核对" in review["notice"]
    assert set(review) == {"artifact_id", "gaps", "actions", "notice"}
    assert all(review["actions"] not in item["title"] for item in result["items"])


@pytest.mark.parametrize("key", ["civil_complaint", "consumer_complaint", "labor_arbitration"])
def test_generated_template_is_unchanged_and_watermark_survives_edits(key):
    initial = templates.fill_template(key)
    payload = {"template_id": key, "markdown": initial["markdown"]}
    assert templates.personal_draft(initial["name"], payload) == payload
    payload["markdown"] = "正文" * 10000
    saved = templates.personal_draft(initial["name"], payload)
    assert saved["markdown"].endswith(payload["markdown"])
    assert saved["markdown"].count(initial["watermark"]) == 1
    assert templates.personal_draft(initial["name"], saved) == saved


@pytest.mark.parametrize("text", [None, {}, "正文\0", "　", pytest.param("字" * 20001, id="over-limit")])
def test_template_rejects_non_text_or_unsupported_content(text):
    with pytest.raises(AppError):
        templates.personal_draft("民事起诉状", {"template_id": "civil_complaint", "markdown": text})


def test_general_catalog_does_not_expand_personal_whitelist(client, case):
    body = {
        "kind": "template", "title": "律师函",
        "payload": {"template_id": "lawyer_letter", "markdown": "专业文书示例"},
    }
    assert client.post(f"{CASES}/{case['id']}/artifacts", json=body).status_code == 400
    professional = matters.create_matter(1, title="专业案件", role_mode="lawyer")
    saved = client.post(f"{CASES}/{professional['id']}/artifacts", json=body)
    assert saved.status_code == 200 and saved.json()["payload"] == body["payload"]
