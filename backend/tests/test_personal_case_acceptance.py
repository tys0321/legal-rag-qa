"""从咨询创建个人案件的 HTTP 验收，使用独立 FastAPI 实例和临时内存表。"""
from __future__ import annotations

import json

import pytest

from app.repositories import database as db
from app.repositories import matters
from app.repositories.sessions import SessionStore
from .personal_case_http import CASES, client, create, draft, new_session

PREVIEW = f"{CASES}/preview"
SKIP = "请根据已有信息直接分析"


def preview(client, sid):
    response = client.post(PREVIEW, json={"session_id": sid})
    assert response.status_code == 200, response.text
    return response.json()


def test_preview_uses_only_current_topic_and_requires_confirmation(client):
    sid = new_session(
        ("user", "以前在旧公司月薪3500元，旧案已经解决。"),
        ("assistant", "之前咨询的答复"),
        ("user", "新公司拖欠两个月工资，我有劳动合同。"),
        ("assistant", "模型猜测月薪9999元，已经起诉，文书已提交。"),
        ("user", "我想追回工资。"),
        ("user", SKIP),
        start=2,
    )
    body = preview(client, sid)
    assert body["role_mode"] == "user"
    assert body["title"].strip() and body["cause"] == "劳动用工"
    meta = body["meta"]
    assert meta["session_id"] == sid
    assert "新公司" in meta["summary"] and "劳动合同" in meta["summary"]
    assert "工资" in meta["claims"]
    assert meta["monthly_wage"] == ""
    text = json.dumps(body, ensure_ascii=False)
    for forbidden in ("旧公司", "3500", "之前咨询", "9999", "已经起诉", SKIP):
        assert forbidden not in text
    for field in ("materials", "todos"):
        assert meta[field]
        for entry in meta[field]:
            assert entry["label"].strip() and entry["done"] is False
            assert not entry.get("due_date")
    assert not meta.get("deadlines")
    assert client.get(CASES).json() == []
    assert not db.query("SELECT * FROM matter_deadlines")


@pytest.mark.parametrize(("statement", "expected"), [
    ("月薪8000元，公司拖欠工资。", "8000"),
    ("每月工资1.2万元。", "12000"),
    ("两个月工资共计16000元。", ""),
    ("工资大概每月7000到9000元。", ""),
    ("公司还欠我上月工资4500元。", ""),
    ("公司只发了本月工资2000元。", ""),
    ("我月薪 9000 元左右。", ""),
    ("原来月薪8000元，后面月薪9000元。", ""),
    ("同事月薪8500元。", ""),
])
def test_monthly_wage_requires_one_explicit_rate(client, statement, expected):
    sid = new_session(("user", statement))
    assert preview(client, sid)["meta"]["monthly_wage"] == expected


def test_monthly_rate_and_outstanding_pay_are_distinct(client):
    sid = new_session(
        ("user", "我月薪8000元。"),
        ("assistant", "假设欠薪16000元。"),
        ("user", "我的诉求是补发工资2300元。"),
    )
    meta = preview(client, sid)["meta"]
    assert meta["monthly_wage"] == "8000"
    assert "2300" in meta["claims"] and "8000" not in meta["claims"]
    assert "16000" not in json.dumps(meta, ensure_ascii=False)


def test_preview_keeps_only_explicitly_selected_option(client):
    sid = new_session(("user", "我与公司有劳动纠纷。"))
    store = SessionStore()
    selected = "拖欠工资 / 加班费"
    other = "违法解除 / 辞退"
    store.append(sid, "assistant", "请确认情况。", 1, metadata={
        "waiting_for_slot": True,
        "need_slots": [{"key": "claim", "options": [
            {"key": "A", "label": selected}, {"key": "B", "label": other},
        ]}],
    })
    store.append(sid, "user", "A", 1)
    meta = preview(client, sid)["meta"]
    assert selected in meta["claims"] and selected not in meta["summary"]
    assert other not in json.dumps(meta, ensure_ascii=False)


def test_title_omits_personal_details_and_summary_deduplicates_facts(client):
    statement = "我叫示例甲，公司拖欠我两个月工资。"
    sid = new_session(("user", statement), ("user", statement), ("user", "我希望补发工资。"))
    body = preview(client, sid)
    assert "示例甲" not in body["title"]
    assert "工资" in body["title"] or "欠薪" in body["title"]
    assert body["meta"]["summary"].count("公司拖欠") == 1
    assert "补发" in body["meta"]["claims"] and "补发" not in body["meta"]["summary"]


def test_legacy_session_without_saved_topic_excludes_previous_dispute(client):
    store = SessionStore()
    sid = store.create(1)
    store.append(sid, "user", "之前公司拖欠工资，我的月薪8000元。", 1)
    store.append(sid, "assistant", "第一件事的回复。", 1)
    store.append(sid, "user", "换个问题，房东扣了我租房押金怎么办？", 1)
    body = preview(client, sid)
    assert body["cause"] == "房屋租赁"
    assert "押金" in body["meta"]["summary"]
    assert body["meta"]["monthly_wage"] == ""
    assert "8000" not in json.dumps(body, ensure_ascii=False)


@pytest.mark.parametrize("turns", [
    [],
    [("assistant", "这是一条自动欢迎语")],
    [("user", SKIP)],
])
def test_no_user_facts_cannot_create_a_preview(client, turns):
    sid = new_session(*turns)
    assert client.post(PREVIEW, json={"session_id": sid}).status_code == 400


def test_preview_requires_login_and_session_ownership(client):
    sid = new_session(("user", "我有劳动纠纷。"), user=2)
    assert client.post(PREVIEW, json={"session_id": sid}, headers={"X-Test-User": "0"}).status_code == 401
    for candidate in (sid, "missing"):
        assert client.post(PREVIEW, json={"session_id": candidate}).status_code == 404


def test_confirm_edit_check_off_close_and_reopen(client):
    sid = new_session(("user", "公司拖欠我工资怎么办？"))
    body = preview(client, sid)
    body["title"] = "确认时修改的案件名"
    body["meta"]["claims"] = "希望追回欠薪"
    case = create(client, body)
    path = f"{CASES}/{case['id']}"
    assert case["title"] == body["title"]
    assert case["meta"]["claims"] == body["meta"]["claims"]
    assert case["deadline_count"] == 0 and client.get(f"{path}/deadlines").json() == []
    meta = case["meta"]
    meta["summary"] = "已经核对工资单"
    meta["materials"][0]["done"] = True
    meta["todos"][0]["done"] = True
    assert client.patch(path, json={"meta": meta, "status": "closed"}).status_code == 200
    closed = client.get(path).json()
    assert closed["status"] == "closed" and closed["meta"] == meta
    assert client.patch(path, json={"status": "open"}).status_code == 200
    reopened = client.get(path).json()
    assert reopened["status"] == "open" and reopened["meta"] == meta


def test_duplicate_submission_does_not_overwrite_saved_changes(client):
    sid = new_session(("user", "公司拖欠工资。"))
    original = create(client, draft(sid))
    body = draft(sid)
    body["title"] = "重复点保存"
    assert client.post(CASES, json=body).status_code == 409
    assert client.get(CASES, params={"role_mode": "user"}).json() == [original]
    other_sid = new_session(("user", "另一个案件。"))
    assert create(client, draft(other_sid))["id"] != original["id"]


def test_role_filter_and_per_user_edit_delete(client):
    sid = new_session(("user", "工资尚未发放"))
    case = create(client, draft(sid))
    matters.create_matter(1, title="同一账户的律师案件", role_mode="lawyer")
    path = f"{CASES}/{case['id']}"
    other = {"X-Test-User": "2"}
    personal = f"{CASES}?role_mode=user"
    assert client.get(personal).json() == [case]
    assert client.get(personal, headers=other).json() == []
    assert client.get(path, headers=other).status_code == 404
    assert client.patch(path, json={"title": "误改"}, headers=other).status_code == 404
    assert client.delete(path, headers=other).status_code == 404
    assert client.get(path).json() == case
    assert client.delete(path).status_code == 200
    assert client.get(path).status_code == 404
    assert client.get(personal).json() == []


def test_existing_case_survives_source_deletion_without_rebinding(client):
    sid = new_session(("user", "公司尚未发放工资"))
    other = new_session(("user", "另一件工资争议"))
    original = create(client, draft(sid))
    path = f"{CASES}/{original['id']}"
    assert SessionStore().delete(sid, 1)
    assert client.post(PREVIEW, json={"session_id": sid}).status_code == 404
    assert client.get(path).json() == original
    updated = {**original["meta"], "summary": "继续补充材料"}
    assert client.patch(path, json={"meta": updated}).status_code == 200
    for changes in ({"meta": {**updated, "session_id": other}}, {"role_mode": "lawyer"}):
        assert client.patch(path, json=changes).status_code in {400, 422}
    assert client.get(path).json()["meta"] == updated


def test_cannot_archive_another_users_session(client):
    sid = new_session(("user", "本人的案件"), user=2)
    assert client.post(CASES, json=draft(sid)).status_code == 404
    assert client.get(CASES).json() == []


def test_exact_limits_allowed(client):
    body = draft(new_session(("user", "我的工资问题")))
    body.update(title="甲" * 200, cause="乙" * 64)
    body["meta"].update(summary="摘" * 5000, claims="诉" * 2000, monthly_wage="8000.50")
    for key in ("materials", "todos"):
        body["meta"][key] = [{"label": "项" * 200, "done": False} for _ in range(50)]
    saved = create(client, body)
    assert saved["title"] == body["title"]
    assert saved["cause"] == body["cause"]
    assert saved["meta"] == body["meta"]


@pytest.mark.parametrize(("field", "value"), [
    ("title", ""),
    ("title", "  "),
    ("title", "名" * 201),
    ("cause", "因" * 65),
    ("status", "archived"),
    ("summary", "摘" * 5001),
    ("claims", "诉" * 2001),
    ("monthly_wage", "0"),
    ("monthly_wage", "-12"),
    ("monthly_wage", "NaN"),
    ("materials", [{"label": "项" * 201}]),
    ("todos", [{"label": "项" * 201}]),
    ("materials", [{"label": "材料"}] * 51),
    ("todos", [{"label": "待办"}] * 51),
], ids=[
    "empty-title", "blank-title", "long-title", "long-cause", "bad-status",
    "long-summary", "long-claims", "zero", "negative", "non-numeric",
    "long-material", "long-todo", "many-materials", "many-todos",
])
def test_invalid_create_and_update_preserve_previous_data(client, field, value):
    sid = new_session(("user", "工资尚未发放"))
    body = draft(sid)
    changes = {field: value}
    if field in body["meta"]:
        changes = {"meta": {**body["meta"], field: value}}
    assert client.post(CASES, json={**body, **changes}).status_code in {400, 422}
    assert client.get(CASES).json() == []
    saved = create(client, body)
    path = f"{CASES}/{saved['id']}"
    assert client.patch(path, json=changes).status_code in {400, 422}
    assert client.get(path).json() == saved
