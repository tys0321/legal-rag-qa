"""API 集成测试（不依赖真实 LLM 调用）。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.auth import require_admin
from app.main import app


def test_index_served(client: TestClient) -> None:
    resp = client.get("/")
    assert resp.status_code == 200


@pytest.mark.mysql
def test_chat_empty_message_rejected(client: TestClient) -> None:
    # 先注册获取 token
    import uuid

    name = f"api_empty_{uuid.uuid4().hex[:8]}"
    resp = client.post("/api/auth/register", json={"username": name, "password": "secret123"})
    token = resp.json()["token"]
    resp = client.post(
        "/api/chat",
        json={"message": "   "},
        headers={"Authorization": f"Bearer {token}"},
    )
    # 业务层 strip 后拒绝（400）或 pydantic min_length 拒绝（422）均可
    assert resp.status_code in (400, 422)


def test_stats_endpoint_shape(client: TestClient, monkeypatch) -> None:
    assert client.get("/api/stats").status_code == 401
    monkeypatch.setitem(app.dependency_overrides, require_admin,
                        lambda: {"role": "admin", "username": "demo", "admin_perms": ["kb"]})
    resp = client.get("/api/stats")
    assert resp.status_code == 200
    assert {"chunk_count", "doc_count", "docs"} <= resp.json().keys()


def test_openapi_schema(client: TestClient) -> None:
    resp = client.get("/openapi.json")
    assert resp.status_code == 200
    paths = resp.json()["paths"]
    assert "/api/chat" in paths
    assert "/api/documents" in paths
