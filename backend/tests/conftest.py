"""共享测试边界。普通回归离线运行，真实写入只允许指定的测试库。"""
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.repositories import database as db


@pytest.fixture(autouse=True)
def isolate_services(request, monkeypatch, tmp_path):
    from app import main
    from app.api import lawyer_api
    from app.repositories import vector_store
    from app.services import backup, llm

    data = tmp_path / "data"
    monkeypatch.setattr(main, "setup_logging", lambda **kwargs: None)
    monkeypatch.setattr(backup, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(backup, "BACKUP_DIR", data / "backups")
    monkeypatch.setattr(lawyer_api, "CERT_DIR", data / "certs")
    monkeypatch.setattr(settings, "upload_dir", data / "uploads")
    monkeypatch.setattr(settings, "session_dir", data / "sessions")
    monkeypatch.setattr(settings, "vector_store_dir", data / "vectorstore")
    monkeypatch.setattr(settings, "library_db", None)
    monkeypatch.setattr(vector_store, "_store", None)
    monkeypatch.setattr(settings, "rerank_mode", "heuristic")
    monkeypatch.setattr(settings, "deepseek_api_key", "")
    monkeypatch.setattr(llm, "get_client", lambda: pytest.fail("测试不应访问云端模型"))

    if request.node.get_closest_marker("mysql"):
        database = os.getenv("TEST_MYSQL_DATABASE", "").strip()
        if not database:
            pytest.skip("需显式提供独立的 TEST_MYSQL_DATABASE")
        if database.casefold() == settings.mysql_database.casefold() or not database.isidentifier():
            pytest.fail("请指定与业务库不同的独立测试库")
        monkeypatch.setattr(settings, "mysql_database", database)
    else:
        monkeypatch.setattr(db, "init_db", lambda: None)
        monkeypatch.setattr(db.pymysql, "connect", lambda *a, **kw: pytest.fail("离线测试意外连接 MySQL"))


@pytest.fixture
def client():
    """真实接口测试要走应用启动流程。"""
    from app.main import app

    with TestClient(app) as http:
        yield http


@pytest.fixture
def tool_client(monkeypatch):
    """工具接口测试只校验请求与返回，屏蔽日志和历史记录写入。"""
    from app.api import calculators_api, contracts_api, opinions_api, templates_api
    from app.core.auth import get_current_user
    from app.main import app

    monkeypatch.setitem(app.dependency_overrides, get_current_user,
                        lambda: {"id": 1, "username": "tester", "role": "user"})
    for module in (calculators_api, contracts_api, opinions_api, templates_api):
        monkeypatch.setattr(module, "log_action", lambda *args, **kwargs: None)
        monkeypatch.setattr(module, "save_record", lambda *args, **kwargs: None)
    with TestClient(app) as http:
        yield http
