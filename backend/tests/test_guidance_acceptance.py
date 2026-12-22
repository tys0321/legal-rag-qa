"""个人案件建议、文书版本与 Word 导出的端到端接口测试。"""
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from unittest.mock import Mock

import pytest
from docx import Document

from app.api.export_api import router as export_router
from app.repositories import matters
from app.services import llm, personal_analysis
from .personal_case_http import CASES, client, create, draft, new_session

OTHER = {"X-Test-User": "2"}
TITLES = {
    "civil_complaint": "民事起诉状",
    "labor_arbitration": "劳动人事争议仲裁申请书",
    "consumer_complaint": "消费投诉书",
}
STAMP = "AI 生成草稿，须人工审核"


@pytest.fixture(autouse=True)
def only_local_operations(monkeypatch):
    blocked = Mock(side_effect=AssertionError("读取建议和保存文书不得调用模型或检索"))
    monkeypatch.setattr(llm, "chat", blocked)
    monkeypatch.setattr(personal_analysis, "chat", blocked)
    monkeypatch.setattr(personal_analysis, "get_store", blocked)
    yield
    blocked.assert_not_called()


@pytest.fixture
def case(client):
    return create(client, draft(new_session(("user", "我想核对银行工资记录。"))))


def path(case):
    return f"{CASES}/{case['id']}"


def guidance(client, case):
    response = client.get(f"{path(case)}/guidance")
    assert response.status_code == 200, response.text
    return response.json()


def report(case, detail):
    return matters.add_artifact(
        1, case["id"], kind="opinion", title="案件初步分析", payload={
            "facts": "假设事实", "gaps": detail, "analysis": "测试内容[1]",
            "actions": "请核对材料", "risk_level": "L3",
            "sources": [{"id": "a1", "doc_id": "doc", "category": "法律",
                         "title": "甲例法", "article": "第一条", "text": "示例", "score": 0.96}],
        },
    )


def test_guidance_reorders_user_tasks_without_mutating_stored_data(client, case):
    initial = guidance(client, case)
    today = date.fromisoformat(initial["today"])
    assert today == datetime.now(timezone(timedelta(hours=8))).date()
    assert initial["closed"] is False and initial["report_review"] is None
    assert initial["pending_todos"] == initial["missing_materials"] == 1
    assert initial["evidence_count"] == 0
    assert [item["kind"] for item in initial["items"]] == ["material", "todo"]
    assert client.get(path(case)).json() == case

    todos = [
        {"label": "核对转账", "done": False},
        {"label": "确认时间", "done": False, "due_date": (today + timedelta(days=7)).isoformat()},
        {"label": "今日事项", "done": False, "due_date": today.isoformat()},
        {"label": "已核实", "done": True, "due_date": (today - timedelta(days=1)).isoformat()},
        {"label": "联系对方", "done": False, "due_date": (today - timedelta(days=2)).isoformat()},
    ]
    response = client.patch(path(case), json={"meta": {"todos": todos}})
    assert response.status_code == 200
    before = response.json()
    result = guidance(client, case)
    assert result["pending_todos"] == 4
    items = result["items"]
    assert [it["kind"] for it in items] == ["todo", "todo", "todo", "material", "todo"]
    assert [it["priority"] for it in items[:3]] == ["overdue", "today", "upcoming"]
    assert [it["index"] for it in items] == [4, 2, 1, 0, 0]
    assert all(it["due_date"] == todos[it["index"]].get("due_date")
               for it in items if it["kind"] == "todo")
    assert client.get(path(case)).json() == before
    assert client.get(f"{path(case)}/deadlines").json() == []

    done = {key: [{**item, "done": True} for item in before["meta"][key]]
            for key in ("todos", "materials")}
    assert client.patch(path(case), json={"meta": done}).status_code == 200
    final = guidance(client, case)
    assert final["missing_materials"] == final["pending_todos"] == 0
    assert final["items"] == []


def test_saved_excerpts_change_one_reminder_and_deletion_removes_it(client, case):
    url = f"{path(case)}/artifacts"
    ids = []
    for name in ("工资流水", "聊天记录"):
        saved = client.post(url, json={"kind": "evidence", "title": name,
                                      "payload": {"text": "虚构内容，待本人核对"}})
        assert saved.status_code == 200
        ids.append(saved.json()["id"])
        state = guidance(client, case)
        assert state["evidence_count"] == len(ids) and state["missing_materials"] == 1
        assert [it["kind"] for it in state["items"]] == ["material", "evidence", "todo"]
        assert state["items"][1]["index"] is None
    for aid in ids:
        assert client.delete(f"{url}/{aid}").status_code == 200
    result = guidance(client, case)
    assert result["evidence_count"] == 0
    assert all(it["kind"] != "evidence" for it in result["items"])


def test_ocr_and_truncation_reminders_never_include_raw_evidence(client, case):
    upload = client.post(f"{path(case)}/artifacts", json={
        "kind": "evidence", "title": "模拟扫描页",
        "payload": {"text": "不应在建议中复述的内容", "ocr": True, "truncated": True},
    })
    assert upload.status_code == 200
    state = guidance(client, case)
    evidence = next(item for item in state["items"] if item["kind"] == "evidence")
    assert "识别" in evidence["detail"] and "截断" in evidence["detail"]
    assert "不应在建议中复述的内容" not in str(state)


def test_latest_valid_analysis_is_displayed_and_closed_cases_are_quiet(client, case):
    previous = report(case, "第一版待核事项")
    latest = report(case, "第二版待核事项")
    matters.add_artifact(1, case["id"], kind="opinion", title="案件初步分析",
                         payload={"gaps": "不完整报告", "actions": "不应显示", "sources": []})
    for title, ref in [("其他分析", None), ("案件初步分析", 9)]:
        matters.add_artifact(1, case["id"], kind="opinion", title=title,
                             ref_record_id=ref, payload=previous["payload"])
    review = guidance(client, case)["report_review"]
    assert review["artifact_id"] == latest["id"]
    assert review["gaps"] == latest["payload"]["gaps"]
    assert review["actions"] == latest["payload"]["actions"]
    assert review["notice"].strip()
    assert client.delete(f"{path(case)}/artifacts/{latest['id']}").status_code == 200
    assert guidance(client, case)["report_review"]["artifact_id"] == previous["id"]
    assert client.patch(path(case), json={"status": "closed"}).status_code == 200
    archived = guidance(client, case)
    assert archived["closed"] and not archived["items"] and archived["report_review"] is None
    assert client.patch(path(case), json={"status": "open"}).status_code == 200
    assert guidance(client, case)["report_review"]["artifact_id"] == previous["id"]


def test_guidance_is_scoped_to_one_personal_case(client, case):
    report(case, "只属于第一案")
    another = create(client, draft(new_session(("user", "另一份记录"))))
    assert guidance(client, another)["report_review"] is None
    professional = matters.create_matter(1, title="专业事项", role_mode="lawyer")
    assert client.get(f"{path(professional)}/guidance").status_code == 404
    assert client.get(f"{path(case)}/guidance", headers=OTHER).status_code == 404
    assert client.get(f"{path(case)}/guidance", headers={"X-Test-User": "0"}).status_code == 401


def template(text, key="labor_arbitration"):
    return {"kind": "template", "title": TITLES[key], "payload": {"template_id": key, "markdown": text}}


@pytest.mark.parametrize("key", TITLES)
def test_saved_versions_read_back_and_export_exact_edited_content(client, case, key):
    client.app.include_router(export_router)
    url = f"{path(case)}/artifacts"
    original = template("## 初稿\n待查金额2200元。", key)
    updated = template(f"> {STAMP}\n## 手工修改\n更正金额1850元。\n补充说明甲。", key)
    first = client.post(url, json=original)
    assert first.status_code == 200, first.text
    second = client.post(url, json=updated)
    assert second.status_code == 200, second.text
    assert first.json()["id"] != second.json()["id"]
    versions = client.get(url).json()
    assert versions == [second.json(), first.json()]
    assert "2200" in versions[1]["payload"]["markdown"]
    for item in versions:
        assert item["title"] == TITLES[key] and item["kind"] == "template"
        assert item["payload"]["template_id"] == key
        assert item["payload"]["markdown"].count(STAMP) == 1
    edited = versions[0]
    payload = {"title": edited["title"], "markdown": edited["payload"]["markdown"], "format": "docx"}
    assert client.post("/api/export", json=payload, headers={"X-Test-User": "0"}).status_code == 401
    download = client.post("/api/export", json=payload)
    assert download.status_code == 200, download.text
    assert "wordprocessingml.document" in download.headers["content-type"]
    assert ".docx" in download.headers["content-disposition"]
    document = Document(BytesIO(download.content))
    text = "\n".join(p.text for p in document.paragraphs)
    assert TITLES[key] in text and STAMP in text
    assert "手工修改\n更正金额1850元。\n补充说明甲。" in text
    assert "2200" not in text


def test_template_history_deletion_and_editing_are_case_specific(client, case):
    another = create(client, draft(new_session(("user", "另一个案子"))))
    url = f"{path(case)}/artifacts"
    other_url = f"{path(another)}/artifacts"
    body = template("仅供本人核查的虚构内容")
    assert client.post(url, json=body, headers=OTHER).status_code == 404
    saved = client.post(url, json=body)
    assert saved.status_code == 200
    aid = saved.json()["id"]
    assert client.get(url, headers=OTHER).status_code == 404
    assert client.get(other_url).json() == []
    assert client.delete(f"{other_url}/{aid}").status_code == 404
    assert client.delete(f"{url}/{aid}", headers=OTHER).status_code == 404
    assert client.get(url).json() == [saved.json()]
    assert client.delete(f"{url}/{aid}").status_code == 200
    assert client.get(url).json() == []


def test_maximum_length_version_can_be_saved_again_without_duplicate_watermark(client, case):
    url = f"{path(case)}/artifacts"
    raw = "例" * 20000
    for _ in range(2):
        response = client.post(url, json=template(raw))
        assert response.status_code == 200, response.text[:200]
        raw = response.json()["payload"]["markdown"]
        assert raw.count(STAMP) == 1 and raw.count("例") == 20000


@pytest.mark.parametrize("field", [
    "blank", "only-stamp", "too-long", "wrong-title", "unknown", "extra", "record",
])
def test_invalid_templates_do_not_leave_versions(client, case, field):
    body = template("申请事项正文")
    if field == "wrong-title":
        body["title"] = "错误的标题"
    elif field == "unknown":
        body["payload"]["template_id"] = "unknown"
    elif field == "extra":
        body["payload"]["extra"] = "无关数据"
    elif field == "record":
        body["ref_record_id"] = 18
    else:
        body["payload"]["markdown"] = {"blank": "  ", "only-stamp": f"> {STAMP}", "too-long": "字" * 20001}[field]
    url = f"{path(case)}/artifacts"
    assert client.post(url, json=body).status_code in {400, 422}
    assert client.get(url).json() == []
