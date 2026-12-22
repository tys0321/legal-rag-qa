"""M7：消息反馈（有用/无用）+ 管理端列表。"""
from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.auth import get_current_user, require_admin
from app.main import app
from app.repositories import database as db
from app.repositories.sessions import SessionStore
from app.schemas.chat import AnswerSectionOut
from app.services.rag import RagResult

pytestmark = pytest.mark.mysql


def _as_user(user_id: int = 1, username: str = "tester", role: str = "user") -> None:
    user = {"id": user_id, "username": username, "role": role}
    app.dependency_overrides[get_current_user] = lambda: user
    if role == "admin":
        app.dependency_overrides[require_admin] = lambda: user
    else:
        app.dependency_overrides.pop(require_admin, None)


@pytest.fixture()
def client() -> TestClient:
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _ensure_user(user_id: int = 1, username: str = "tester", role: str = "user") -> None:
    row = db.query_one("SELECT id FROM users WHERE id = ?", (user_id,))
    if row:
        return
    db.execute(
        "INSERT INTO users (id, username, password_hash, salt, role) VALUES (?, ?, ?, ?, ?)",
        (user_id, username, "x", "y", role),
    )


def test_feedback_flow(client: TestClient) -> None:
    db.init_db()

    _ensure_user(1, "tester", "user")

    store = SessionStore()
    sid = store.create(1, "反馈测试问题")
    store.append(sid, "user", "公司拖欠工资怎么办", 1)
    mid = store.append(sid, "assistant", "可依法申请劳动仲裁。", 1)
    assert mid

    _as_user(1, "tester", "user")
    bad = client.post(f"/api/chat/{mid}/feedback", json={"rating": "maybe"})
    assert bad.status_code == 400

    ok = client.post(
        f"/api/chat/{mid}/feedback",
        json={"rating": "useful", "comment": "有帮助"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["rating"] == "useful"

    ok2 = client.post(f"/api/chat/{mid}/feedback", json={"rating": "useless"})
    assert ok2.status_code == 200
    assert ok2.json()["rating"] == "useless"

    # 依赖覆盖为根管理员 tys（不写库，避免与真实 tys 冲突）
    _as_user(99, "tys", "admin")
    lst = client.get("/api/admin/feedbacks?limit=20")
    assert lst.status_code == 200, lst.text
    body = lst.json()
    assert body["total"] >= 1
    hit = next(x for x in body["items"] if x["message_id"] == mid)
    assert "拖欠工资" in (hit.get("question_preview") or "")

    detail = client.get(f"/api/admin/feedbacks/{hit['id']}")
    assert detail.status_code == 200, detail.text
    d = detail.json()
    assert "拖欠工资" in d["question"]
    assert "劳动仲裁" in d["answer"]
    assert d["rating"] == "useless"


def test_chat_returns_message_id(client: TestClient) -> None:
    db.init_db()
    _ensure_user(1, "tester", "user")
    _as_user(1, "tester", "user")

    fake = RagResult(answer="测试回答", mode="fast", routed_reason="fast")
    with patch("app.api.chat.get_chat_service") as gs:
        svc = gs.return_value
        svc.ask.return_value = (fake, "abc123", 4242)
        resp = client.post("/api/chat", json={"message": "你好", "skip_slots": True})
    assert resp.status_code == 200
    assert resp.json()["message_id"] == 4242
    assert resp.json()["answer_sections"] == []


def test_consultation_sections_survive_session_reload(client: TestClient) -> None:
    _ensure_user(1)
    _as_user()
    result = RagResult(
        answer="**检索材料摘录**\n\n第一条 交接前核对编号[1]。",
        answer_sections=[AnswerSectionOut(kind="excerpt", text="第一条 交接前核对编号[1]。", source_refs=[1])],
        sources=[dict(id="a", doc_id="d", title="示例规定", category="模拟", article="第一条",
                      text="第一条 交接前核对编号。", score=0.8)],
    )
    with patch("app.services.chat_service.answer", return_value=result):
        reply = client.post("/api/chat", json={"message": "交接时如何核对编号？", "skip_slots": True})
    assert reply.status_code == 200, reply.text
    body = reply.json()
    restored = client.get(f"/api/sessions/{body['session_id']}/messages")
    assert restored.status_code == 200, restored.text
    last = restored.json()["messages"][-1]
    assert last["content"] == body["answer"]
    assert last["metadata"]["answer_sections"] == body["answer_sections"]
    assert last["metadata"]["sources"][0]["id"] == body["sources"][0]["id"]
