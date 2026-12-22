"""隔离的案件接口测试环境，真实路由，内存数据，禁用外部调用。"""
import sqlite3

import pytest
from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.api.matters_api import router
from app.core.auth import get_current_user
from app.core.errors import AppError
from app.repositories import database as db
from app.repositories.sessions import SessionStore
from app.services import llm, slots

CASES = "/api/matters"


@pytest.fixture
def client(monkeypatch):
    # FastAPI 在工作线程执行同步路由。测试仅使用顺序请求。
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.create_function("NOW", 0, lambda: "2026-01-01 00:00:00")
    conn.create_function("CURDATE", 0, lambda: "2026-01-01")
    conn.executescript("""
        CREATE TABLE sessions (id TEXT PRIMARY KEY, user_id INTEGER, title TEXT, updated_at TEXT);
        CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT,
                               content TEXT, meta_json TEXT);
        CREATE TABLE session_slots (session_id TEXT PRIMARY KEY, scene TEXT, slots_json TEXT);
        CREATE TABLE matters (
            id INTEGER PRIMARY KEY, user_id INTEGER, title TEXT, case_no TEXT, cause TEXT,
            role_mode TEXT, status TEXT, meta_json TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        PRAGMA foreign_keys = ON;
        CREATE TABLE matter_artifacts (
            id INTEGER PRIMARY KEY, matter_id INTEGER REFERENCES matters(id) ON DELETE CASCADE,
            kind TEXT, title TEXT, ref_record_id INTEGER, payload_json TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE matter_deadlines (
            id INTEGER PRIMARY KEY, matter_id INTEGER, label TEXT, due_date TEXT, calc_key TEXT,
            done INTEGER, created_at TEXT
        );
    """)

    def query(sql, params=()):
        return [dict(row) for row in conn.execute(sql, params)]

    def query_one(sql, params=()):
        return next(iter(query(sql, params)), None)

    def forbid_external(*args, **kwargs):
        pytest.fail("个人案件流程不应访问外部数据库或模型")

    monkeypatch.setattr(db, "get_conn", forbid_external)
    monkeypatch.setattr(db, "execute", conn.execute)
    monkeypatch.setattr(db, "query", query)
    monkeypatch.setattr(db, "query_one", query_one)
    monkeypatch.setattr(llm, "get_client", forbid_external)

    app = FastAPI()
    app.include_router(router)

    def test_user(x_test_user: int = Header(default=1)):
        if not x_test_user:
            raise AppError("未登录", 401)
        return {"id": x_test_user, "role": "user"}

    app.dependency_overrides[get_current_user] = test_user

    @app.exception_handler(AppError)
    async def handle_error(_, exc):
        return JSONResponse({"error": exc.message}, status_code=exc.status_code)

    try:
        with TestClient(app) as http:
            yield http
    finally:
        conn.close()


def new_session(*turns, user=1, start=0):
    store = SessionStore()
    sid = store.create(user, first_message=turns[0][1] if turns else "")
    for role, content in turns:
        store.append(sid, role, content, user)
    slots.save_session_slots(sid, "劳动用工", {"_start": start})
    return sid


def draft(sid):
    return {
        "title": "工资争议",
        "cause": "劳动用工",
        "role_mode": "user",
        "meta": {
            "session_id": sid,
            "summary": "工资尚未发放",
            "claims": "希望补发工资",
            "monthly_wage": "",
            "materials": [{"label": "核对工资单", "done": False}],
            "todos": [{"label": "补充入职时间", "done": False}],
        },
    }


def create(client, body):
    response = client.post(CASES, json=body)
    assert response.status_code in {200, 201}, response.text
    return response.json()
