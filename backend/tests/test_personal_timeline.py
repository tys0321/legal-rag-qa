"""个人时间线仅存用户补充的事件和待办计划，原始摘录仍由材料接口管理。"""
import pytest

from .personal_case_http import CASES, client, create, draft, new_session


@pytest.fixture()
def path(client):
    case = create(client, draft(new_session(("user", "公司拖欠工资"))))
    return f"{CASES}/{case['id']}"


def test_personal_calendar_roundtrip_and_partial_edits(client, path):
    original = client.get(path).json()["meta"]
    event = {"day": "2024-02-29", "label": "收到工资单"}
    task = {**original["todos"][0], "done": True, "due_date": "2026-12-31"}
    for patch in ({"events": [event]}, {"todos": [task]}, {"summary": "已核对工资单"}):
        assert client.patch(path, json={"meta": patch}).status_code == 200
    meta = client.get(path).json()["meta"]
    assert meta == {**original, "todos": [task], "events": [event], "summary": "已核对工资单"}
    assert client.get(path + "/deadlines").json() == []
    assert client.get(path + "/artifacts").json() == []
    clear = {"events": [], "todos": [{**task, "due_date": None}]}
    meta = client.patch(path, json={"meta": clear}).json()["meta"]
    assert not meta["events"] and "due_date" not in meta["todos"][0]


@pytest.mark.parametrize("day", ["2025-02-29", "2025-01-32", "20250520", "下周一", 1, "0000-01-01"])
def test_reject_unreliable_days(client, path, day):
    original = client.get(path).json()
    for key, field in (("todos", "due_date"), ("events", "day")):
        patch = {key: [{field: day, "label": "核对材料"}]}
        assert client.patch(path, json={"meta": patch}).status_code == 400
    assert client.get(path).json() == original


def test_personal_events_limited_and_private(client, path):
    event = {"label": "核对工资", "day": "2025-12-31"}
    for events in ([event] * 101, [{**event, "label": "  "}], [{**event, "label": "字" * 301}]):
        assert client.patch(path, json={"meta": {"events": events}}).status_code == 400
    other = {"X-Test-User": "2"}
    assert client.patch(path, json={"meta": {"events": [event]}}, headers=other).status_code == 404
    assert client.get(path, headers=other).status_code == 404
    assert not client.get(path).json()["meta"].get("events")
