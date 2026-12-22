"""咨询草稿箱 HTTP 验收。使用真实路由与仓储，账号、审计和数据库隔离。"""
import pytest
from fastapi import Header

from app.api import leads_api
from app.core.auth import get_current_user
from app.core.errors import AppError
from app.repositories import database as db
from app.repositories import lawyers, leads
from .personal_case_http import client

LEADS = "/api/leads"
DRAFTS = f"{LEADS}/drafts"
INITIAL = {"title": "  工资争议  "}
FINAL = {
    "title": "  补发工资  ", "summary": "  已向公司提交工资单  ",
    "scene": "劳动用工", "region": "  北京市  ", "contact": "13812345678",
    "allow_push": True, "firm_visible": True, "publish": True,
}


def as_user(uid):
    return {"X-Test-User": str(uid)}


@pytest.fixture
def http(client, monkeypatch):
    # 复用案件测试的内存连接及外键开关，保留生产库授权默认值和事件级联。
    db.execute("""
        CREATE TABLE leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            title TEXT NOT NULL, summary TEXT NOT NULL, scene TEXT NOT NULL,
            region TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'draft',
            claimed_by INTEGER, firm_visible INTEGER NOT NULL DEFAULT 0,
            contact_masked TEXT NOT NULL DEFAULT '', allow_push INTEGER NOT NULL DEFAULT 1,
            virtual_number TEXT NOT NULL DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    db.execute("""
        CREATE TABLE lead_events (
            id INTEGER PRIMARY KEY, lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
            actor_id INTEGER, event_type TEXT NOT NULL, detail TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    def account(x_test_user: int = Header(default=1)):
        if not x_test_user:
            raise AppError("未登录", 401)
        return {"id": x_test_user, "username": f"test{x_test_user}",
                "role": "admin" if x_test_user == 5 else "user"}

    monkeypatch.setattr(lawyers, "is_admin_user", lambda uid: uid == 5)
    monkeypatch.setattr(lawyers, "get_profile", lambda uid: {
        3: {"profession": "lawyer", "status": "pending"},
        4: {"profession": "lawyer", "status": "approved"},
    }.get(uid))
    monkeypatch.setattr(leads_api, "log_action", lambda *args, **kwargs: None)
    client.app.include_router(leads_api.router)
    client.app.dependency_overrides[get_current_user] = account
    return client


def ok(response):
    assert response.status_code in {200, 201}, response.text
    return response.json()


def new_draft(http):
    return ok(http.post(DRAFTS, json=INITIAL))


def test_save_edit_publish_and_withdraw_keep_one_record(http):
    row = new_draft(http)
    lead_id = row["id"]
    url = f"{LEADS}/{lead_id}"
    assert row["status"] == "draft" and row["title"] == "工资争议"
    assert not any(row[k] for k in ("summary", "scene", "region", "contact_masked", "firm_visible", "allow_push"))
    assert [e["event_type"] for e in row["events"]] == ["created"]

    body = dict(title="草稿标题", summary="仅保留在草稿的内容", scene="房屋租赁", region="上海市")
    edited = ok(http.put(f"{url}/draft", json=body))
    assert edited["id"] == lead_id and edited["status"] == "draft"
    assert body.items() <= ok(http.get(url)).items()
    assert not any(e["event_type"] == "published" for e in edited["events"])
    assert ok(http.get(f"{LEADS}?scope=plaza", headers=as_user(4)))["items"] == []

    published = ok(http.post(f"{url}/publish", json=FINAL))
    assert published["id"] == lead_id and published["status"] == "open"
    for field in body:
        assert published[field] == FINAL[field].strip()
    assert published["contact_masked"] == "138****5678"
    assert published["firm_visible"] and published["allow_push"]
    assert [e["event_type"] for e in published["events"]].count("published") == 1
    assert "仅保留在草稿的内容" not in str(ok(http.get(url, headers=as_user(4))))
    for scope, uid in (("mine", 1), ("plaza", 4)):
        items = ok(http.get(f"{LEADS}?scope={scope}", headers=as_user(uid)))["items"]
        assert [item["id"] for item in items] == [lead_id]

    cancelled = ok(http.post(f"{url}/status", json={"status": "cancelled"}))
    assert cancelled["status"] == "cancelled"
    assert ok(http.get(f"{LEADS}?scope=plaza", headers=as_user(4)))["items"] == []


def test_masks_private_fields_before_saving_or_publishing(http):
    numbers = ["138-1111-2222", "11010519910101234X", "13912345678"]
    body = dict(title=f"咨询 {numbers[0]}", summary=f"证件{numbers[1]}", region=f"北京 {numbers[2]}")

    def checked(response):
        result = ok(response)
        stored = db.query("SELECT * FROM leads") + db.query("SELECT * FROM lead_events")
        for number in numbers + [FINAL["contact"]]:
            assert number not in str(result)
            assert number not in str(stored)
        return result

    row = checked(http.post(DRAFTS, json=body))
    url = f"{LEADS}/{row['id']}"
    checked(http.put(f"{url}/draft", json=dict(body, scene="劳动用工")))
    checked(http.post(f"{url}/publish", json={**FINAL, **body}))


@pytest.mark.parametrize("uid", [0, 2, 3, 4, 5])
def test_only_author_can_change_draft(http, uid):
    row = new_draft(http)
    url = f"{LEADS}/{row['id']}"
    headers = as_user(uid)
    denied = 403 if uid else 401
    if uid != 5:  # 保留管理账号的查看权限。
        assert http.get(url, headers=headers).status_code == denied
    if uid:
        assert ok(http.get(f"{LEADS}?scope=mine", headers=headers))["items"] == []
    else:
        assert http.post(DRAFTS, json=INITIAL, headers=headers).status_code == 401
    if uid in (3, 4):
        assert ok(http.get(f"{LEADS}?scope=plaza", headers=headers))["items"] == []
        assert http.post(f"{url}/claim", headers=headers).status_code in {400, 403}
    assert http.put(f"{url}/draft", json={"title": "他人修改"}, headers=headers).status_code == denied
    assert http.post(f"{url}/publish", json=FINAL, headers=headers).status_code == denied
    assert http.delete(f"{url}/draft", headers=headers).status_code == denied
    assert ok(http.get(url)) == row


@pytest.mark.parametrize("fields", [
    {"title": "  工 "}, {"title": "题" * 121}, {"summary": "事" * 4001},
    {"region": "区" * 65}, {"scene": "未开放的场景"},
    {"contact": "13812345678"}, {"publish": True}, {"firm_visible": True}, {"allow_push": True},
])
def test_invalid_draft_or_publication_fields_rejected(http, fields):
    row = new_draft(http)
    url = f"{LEADS}/{row['id']}"
    body = {**INITIAL, **fields}
    assert http.post(DRAFTS, json=body).status_code in {400, 422}
    assert http.put(f"{url}/draft", json=body).status_code in {400, 422}
    assert ok(http.get(url)) == row
    assert len(ok(http.get(f"{LEADS}?scope=mine"))["items"]) == 1


@pytest.mark.parametrize("fields", [
    {}, {"publish": False}, {"publish": "true"}, {"publish": 1}, {"publish": None},
    {"publish": True, "title": " 一 "}, {"publish": True, "summary": " 内容 "},
    {"publish": True, "region": " 京 "}, {"publish": True, "scene": "  "},
    {"publish": True, "contact": "     "}, {"publish": True, "contact": "138****5678"},
    {"publish": True, "contact": "123456"}, {"publish": True, "allow_push": 1},
    {"publish": True, "firm_visible": "true"},
])
def test_publish_requires_confirmation_and_complete_input(http, fields):
    row = new_draft(http)
    url = f"{LEADS}/{row['id']}"
    data = FINAL.copy()
    del data["publish"]
    assert http.post(f"{url}/publish", json={**data, **fields}).status_code in {400, 422}
    assert ok(http.get(url)) == row


def test_generic_status_cannot_publish_even_as_admin(http):
    row = new_draft(http)
    url = f"{LEADS}/{row['id']}"
    for uid in (1, 5):
        response = http.post(f"{url}/status", json={"status": "open"}, headers=as_user(uid))
        assert response.status_code in {400, 403, 409}
    assert ok(http.get(url)) == row


def test_delete_cascades_only_this_drafts_events_and_rejects_stale_requests(http):
    row = new_draft(http)
    other = new_draft(http)
    url = f"{LEADS}/{row['id']}"
    assert ok(http.delete(f"{url}/draft")) == {"ok": True}
    assert not leads.list_events(row["id"])
    assert http.get(url).status_code == 404
    assert http.delete(f"{url}/draft").status_code == 404
    assert http.put(f"{url}/draft", json=INITIAL).status_code == 404
    assert http.post(f"{url}/publish", json=FINAL).status_code == 404
    assert ok(http.get(f"{LEADS}/{other['id']}")) == other


@pytest.mark.parametrize("direct", [False, True])
def test_legacy_create_and_stale_draft_requests(http, direct):
    data = FINAL.copy()
    if not direct:
        del data["publish"]
    row = ok(http.post(LEADS, json=data))
    url = f"{LEADS}/{row['id']}"
    if not direct:
        assert row["status"] == "draft"
        assert not any(row[k] for k in ("contact_masked", "firm_visible", "allow_push"))
        row = ok(http.post(f"{url}/publish", json=FINAL))
    assert row["status"] == "open"
    assert http.post(f"{url}/publish", json=FINAL).status_code == 409
    assert http.put(f"{url}/draft", json=INITIAL).status_code == 409
    assert http.delete(f"{url}/draft").status_code == 409
    assert ok(http.get(url)) == row
    assert [e["event_type"] for e in row["events"]].count("published") == 1


@pytest.mark.parametrize("action", ["save", "publish", "delete"])
def test_conflicting_publication_between_read_and_write(http, monkeypatch, action):
    """模拟另一页面在读取草稿后、执行写操作前先完成发布。"""
    lead_id = new_draft(http)["id"]
    url = f"{LEADS}/{lead_id}"
    execute = db.execute

    def publish_first(sql, params=()):
        monkeypatch.setattr(db, "execute", execute)
        leads.update_draft(lead_id, 1, **FINAL)
        return execute(sql, params)

    monkeypatch.setattr(db, "execute", publish_first)
    if action == "save":
        response = http.put(f"{url}/draft", json=INITIAL)
    elif action == "publish":
        response = http.post(f"{url}/publish", json=dict(FINAL, title="过期页面"))
    else:
        response = http.delete(f"{url}/draft")
    assert response.status_code == 409
    row = ok(http.get(url))
    assert row["status"] == "open" and row["title"] == FINAL["title"].strip()
    assert [e["event_type"] for e in row["events"]].count("published") == 1
