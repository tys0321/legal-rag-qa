"""故障注入只操作 pytest 临时索引和上传目录。"""
import json
from unittest.mock import Mock
from zipfile import ZipFile

import numpy as np
import pytest

from app.core.config import settings
from app.repositories import database as db, index_files as files
from app.repositories.vector_store import VectorStore, get_store, reset_store
from app.services import backup
from app.services.chunker import Chunk


def add(store, key):
    store.add_chunks([Chunk("示例 " + key, key, key, "模拟")], [[1, 0]])


def keys(store):
    return sorted(store.stats()["docs"])


def legacy(path):
    np.save(path / "vectors.npy", np.array([[1, 0]], dtype=np.float32))
    meta = dict(id="old#0", doc_id="old", category="模拟", title="旧样本", text="示例", page=1)
    (path / "meta.jsonl").write_text(json.dumps(meta), encoding="utf-8")


def test_load_old_pair_only_migrates_on_write_and_can_revert(tmp_path):
    legacy(tmp_path)
    store = VectorStore(tmp_path)
    assert keys(store) == ["old"]
    assert not (tmp_path / files.POINTER).exists()
    add(store, "new")
    index = files.IndexFiles(tmp_path, settings.embedding_model)
    active, previous = index.current()
    assert previous == "legacy"
    assert keys(VectorStore(tmp_path)) == ["new", "old"]
    assert index.rollback() == "legacy"
    assert keys(VectorStore(tmp_path)) == ["old"]
    with pytest.raises(RuntimeError, match="已切换"):
        add(store, "stale")
    assert index.rollback() == active
    assert keys(VectorStore(tmp_path)) == ["new", "old"]


def test_retains_complete_previous_revision_and_rejects_corrupt_active(tmp_path):
    store = VectorStore(tmp_path)
    add(store, "a")
    add(store, "b")
    store.remove_doc("a")
    index = files.IndexFiles(tmp_path, settings.embedding_model)
    version, previous = index.current()
    assert {d.name for d in index.versions.iterdir()} == {version, previous}
    meta = index.directory(version) / "meta.jsonl"
    meta.write_bytes(meta.read_bytes().replace(b"b#0", b"x#0"))
    with pytest.raises(ValueError, match="校验失败"):
        VectorStore(tmp_path).load()
    assert index.rollback() == previous
    assert keys(VectorStore(tmp_path)) == ["a", "b"]


@pytest.mark.parametrize("failure", ["no_space", "metadata", "pointer", "interrupted"])
@pytest.mark.parametrize("action", ["add", "remove"])
def test_failed_write_preserves_memory_and_restart(tmp_path, monkeypatch, failure, action):
    store = VectorStore(tmp_path)
    add(store, "initial")
    old = (tmp_path / files.POINTER).read_bytes()
    error = InterruptedError("interrupted") if failure == "interrupted" else OSError("disk full")
    if failure == "no_space":
        monkeypatch.setattr(np, "save", Mock(side_effect=error))
    elif failure == "metadata":
        monkeypatch.setattr(files, "_write", Mock(side_effect=error))
    else:
        monkeypatch.setattr(files.os, "replace", Mock(side_effect=error))
    with pytest.raises(OSError):
        add(store, "next") if action == "add" else store.remove_doc("initial")
    assert (tmp_path / files.POINTER).read_bytes() == old
    assert keys(store) == keys(VectorStore(tmp_path)) == ["initial"]
    assert len(list((tmp_path / "versions").iterdir())) == 1


def test_process_death_before_and_after_pointer_replace(tmp_path, monkeypatch):
    import os
    import subprocess
    import sys
    from pathlib import Path

    add(VectorStore(tmp_path), "initial")
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1]))
    script = """
import os, sys
from pathlib import Path
from app.repositories.vector_store import VectorStore
from app.services.chunker import Chunk
replace = os.replace
def interrupt(src, dest):
    if sys.argv[2] == 'after':
        replace(src, dest)
    os._exit(25)
os.replace = interrupt
VectorStore(Path(sys.argv[1])).add_chunks([Chunk('sample', 'other', 'other', 'test')], [[1, 0]])
"""
    for moment, expected in (("before", ["initial"]), ("after", ["initial", "other"])):
        result = subprocess.run([sys.executable, "-B", "-c", script, str(tmp_path), moment],
                                timeout=30, env=dict(os.environ))
        assert result.returncode == 25
        assert keys(VectorStore(tmp_path)) == expected


def test_manifest_guards_model_dimension_and_row_count(tmp_path):
    add(VectorStore(tmp_path), "a")
    index = files.IndexFiles(tmp_path, settings.embedding_model)
    path = index.directory(index.current()[0]) / files.MANIFEST
    manifest = json.loads(path.read_text())
    assert (manifest["dimension"], manifest["count"]) == (2, 1)
    for key, value in (("dimension", 3), ("count", 2), ("model", "other")):
        path.write_text(json.dumps({**manifest, key: value}))
        with pytest.raises(ValueError):
            VectorStore(tmp_path).load()


def test_incompatible_input_keeps_previous_index(tmp_path):
    store = VectorStore(tmp_path)
    add(store, "a")
    for bad in ([1, 2, 3], [1, np.nan]):
        with pytest.raises(ValueError):
            store.add_chunks([Chunk("示例", "b", "b", "模拟")], [bad])
        assert keys(store) == keys(VectorStore(tmp_path)) == ["a"]


def test_restore_db_failure_reverts_upload_index_and_memory(monkeypatch):
    store = get_store()
    add(store, "a")
    settings.upload_dir.mkdir(parents=True)
    upload = settings.upload_dir / "note.txt"
    upload.write_text("old")
    monkeypatch.setattr(db, "dump_tables", lambda: {"users": []})
    snapshot = backup.create_snapshot()
    upload.write_text("new")
    add(store, "b")
    before = (settings.vector_store_dir / files.POINTER).read_bytes()
    monkeypatch.setattr(db, "restore_tables", Mock(side_effect=RuntimeError("db error")))
    with pytest.raises(RuntimeError, match="db error"):
        backup.restore_snapshot(snapshot["name"])
    assert upload.read_text() == "new"
    assert (settings.vector_store_dir / files.POINTER).read_bytes() == before
    assert keys(store) == keys(VectorStore(settings.vector_store_dir)) == ["a", "b"]


def test_corrupt_only_revision_can_be_repaired_from_archive(monkeypatch):
    add(get_store(), "intact")
    monkeypatch.setattr(db, "dump_tables", lambda: {"users": []})
    monkeypatch.setattr(db, "restore_tables", Mock())
    snapshot = backup.create_snapshot()
    index = files.IndexFiles(settings.vector_store_dir, settings.embedding_model)
    version, _ = index.current()
    (index.directory(version) / "vectors.npy").write_bytes(b"incomplete")
    reset_store()
    with pytest.raises(ValueError, match="校验失败"):
        get_store()
    backup.restore_snapshot(snapshot["name"])
    reset_store()
    assert keys(get_store()) == ["intact"]


def test_modern_archive_requires_manifest_before_touching_database(monkeypatch):
    backup.BACKUP_DIR.mkdir(parents=True)
    with ZipFile(backup.BACKUP_DIR / "snapshot_missing.zip", "w") as archive:
        archive.writestr("mysql_dump.json", '{"users":[]}')
        archive.writestr("snapshot.json", '{"index_format":1}')
    restore = Mock()
    monkeypatch.setattr(db, "restore_tables", restore)
    with pytest.raises(ValueError, match="缺少索引清单"):
        backup.restore_snapshot("snapshot_missing")
    restore.assert_not_called()


@pytest.mark.parametrize("incomplete", [True, False])
def test_restore_legacy_archive_or_reject_partial_before_db(tmp_path, monkeypatch, incomplete):
    legacy(tmp_path)
    backup.BACKUP_DIR.mkdir(parents=True)
    with ZipFile(backup.BACKUP_DIR / "snapshot_old.zip", "w") as archive:
        archive.writestr("mysql_dump.json", '{"users":[]}')
        archive.write(tmp_path / "meta.jsonl", "vectorstore/meta.jsonl")
        if not incomplete:
            archive.write(tmp_path / "vectors.npy", "vectorstore/vectors.npy")
    store = get_store()
    add(store, "new")
    restore = Mock()
    monkeypatch.setattr(db, "restore_tables", restore)
    if incomplete:
        with pytest.raises(ValueError, match="不完整"):
            backup.restore_snapshot("snapshot_old")
        restore.assert_not_called()
        assert keys(store) == ["new"]
    else:
        backup.restore_snapshot("snapshot_old")
        restore.assert_called_once()
        assert keys(store) == keys(VectorStore(settings.vector_store_dir)) == ["old"]
