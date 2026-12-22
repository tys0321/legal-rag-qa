"""在临时目录验证快照和恢复后的缓存，不操作真实账户或运行中的 API。"""
import pytest

from app.core.auth import require_admin
from app.core.config import settings
from app.main import app
from app.repositories import database as db
from app.services import backup
from app.services.chunker import Chunk
from app.services.document_service import get_document_service


def test_roundtrip(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "vector_store_dir", tmp_path / "other" / "index")
    monkeypatch.setattr(settings, "upload_dir", tmp_path / "other" / "files")
    settings.upload_dir.mkdir(parents=True)
    upload = settings.upload_dir / "sample.txt"
    upload.write_text("sample")
    documents = get_document_service()
    documents.store.add_chunks([Chunk("快照", "one", "示例", "模拟")], vectors=[[1, 0]])
    users = [{"id": 1}]
    monkeypatch.setattr(db, "dump_tables", lambda: {"users": users})
    monkeypatch.setattr(db, "restore_tables", lambda data: users.extend(data["users"]))
    snapshot = backup.create_snapshot("offline sample")
    upload.unlink()
    users.clear()
    documents.store.remove_doc("one")
    assert documents.stats()["doc_count"] == 0
    backup.restore_snapshot(snapshot["name"])
    assert users == [{"id": 1}]
    assert upload.read_text() == "sample"
    assert documents.list_documents()[0]["doc_id"] == "one"
    assert backup.delete_snapshot(snapshot["name"])


def test_incomplete_backup_is_not_listed(monkeypatch):
    def unavailable():
        raise RuntimeError("offline")

    monkeypatch.setattr(db, "dump_tables", unavailable)
    with pytest.raises(RuntimeError, match="offline"):
        backup.create_snapshot()
    assert backup.list_snapshots() == []
    assert not list(backup.BACKUP_DIR.glob("*.partial"))


def test_api_roundtrip(client, monkeypatch):
    from app.api import admin_api

    monkeypatch.setitem(app.dependency_overrides, require_admin, lambda: {
        "role": "admin", "id": 1, "username": "demo", "admin_perms": ["backups"],
    })
    monkeypatch.setattr(admin_api, "log_action", lambda *args: None)
    monkeypatch.setattr(db, "dump_tables", lambda: {"users": [{"id": 23}]})
    restored = {}
    monkeypatch.setattr(db, "restore_tables", restored.update)
    base = "/api/admin/backup"
    assert client.post(f"{base}/nonexistent/restore").status_code == 404
    assert client.delete(f"{base}/nonexistent").status_code == 404
    response = client.post(f"{base}/create")
    assert response.status_code == 200
    name = response.json()["name"]
    assert client.post(f"{base}/{name}/restore").status_code == 200
    assert restored == {"users": [{"id": 23}]}
    assert client.delete(f"{base}/{name}").status_code == 200
    assert not client.get(f"{base}/list").json()["snapshots"]
