"""Startup, readiness and in-process index lifecycle. No application data required."""
from threading import Thread
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, settings
from app.main import app
from app.repositories import database as db
from app.repositories import vector_store as vs
from app.services import embeddings, lexical_kb
from app.services.chunker import Chunk


@pytest.mark.parametrize("initialized,connected", [(True, True), (True, False), (False, True)])
def test_readiness_checks_both_schema_and_connection(monkeypatch, initialized, connected):
    initialize = Mock(side_effect=None if initialized else RuntimeError("schema unavailable"))
    monkeypatch.setattr(db, "init_db", initialize)
    monkeypatch.setattr(db, "ping", lambda: connected)
    http = TestClient(app)
    initialize.assert_not_called()
    with http:
        initialize.assert_called_once_with()
        ready = initialized and connected
        assert http.get("/api/ready").status_code == (200 if ready else 503)
        health = http.get("/api/health").json()
        assert health["schema_ready"] is initialized
        assert health["mysql"] is connected
        assert health["status"] == ("ok" if ready else "degraded")
        assert "mysql_host" not in health and "mysql_database" not in health
        assert "qdrant_url" not in health


def test_actual_backend_does_not_follow_unsupported_setting(monkeypatch):
    monkeypatch.setenv("VECTOR_BACKEND", "qdrant")
    config = Settings()
    assert (config.requested_vector_backend, config.vector_backend) == ("qdrant", "local")


def _chunk(key, text):
    return Chunk(text=text, doc_id=key, title=key, category="案例")


def test_same_size_replacement_does_not_return_removed_chunk(tmp_path, monkeypatch):
    monkeypatch.setattr(embeddings, "is_embedder_ready", lambda: False)
    monkeypatch.setattr(lexical_kb, "lexical_search", lambda *a, **kw: [])
    store = vs.VectorStore(tmp_path)
    store.add_chunks([_chunk("a", "甲方合同"), _chunk("b", "乙方证据"), _chunk("c", "丙方陈述")],
                     vectors=[[1, 0], [0, 1], [0, 1]])
    assert store.search("甲方合同")[0]["doc_id"] == "a"
    assert store.search("甲方签订协议")[0]["doc_id"] == "a"
    # A non-reentrant save inside remove_doc used to hang here.
    worker = Thread(target=store.remove_doc, args=("a",), daemon=True)
    worker.start()
    worker.join(timeout=5)
    assert not worker.is_alive()
    store.add_chunks([_chunk("a", "新合同")], vectors=[[1, 0]])
    assert store.search("甲方") == []
    assert store.search("新合同")[0]["text"] == "新合同"
    assert vs.VectorStore(tmp_path).search("新合同")[0]["text"] == "新合同"
    assert vs.get_store().stats()["chunk_count"] == 0


def test_model_cache_requires_current_readable_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(embeddings, "FASTEMBED_CACHE", tmp_path)
    repo = tmp_path / "models--Qdrant--bge-small-zh-v1.5"
    (repo / "blobs").mkdir(parents=True)
    (repo / "blobs" / "incomplete").write_bytes(b"x" * 1_000_001)
    (repo / "refs").mkdir()
    (repo / "refs" / "main").write_text("a" * 40)
    model = "BAAI/bge-small-zh-v1.5"
    assert embeddings._snapshot(model) is None
    path = repo / "snapshots" / ("a" * 40)
    path.mkdir(parents=True)
    (path / "model_optimized.onnx").write_bytes(b"x" * 1_000_001)
    assert embeddings._snapshot(model) is None
    for name in ("config", "tokenizer", "tokenizer_config", "special_tokens_map"):
        (path / (name + ".json")).write_text("{}")
    assert embeddings._snapshot(model) == path
    (repo / "refs" / "main").write_text("b" * 40)
    assert embeddings._snapshot(model) is None


def test_legacy_fastembed_cache_requires_complete_model(tmp_path, monkeypatch):
    monkeypatch.setattr(embeddings, "FASTEMBED_CACHE", tmp_path)
    model = "BAAI/bge-small-zh-v1.5"
    path = tmp_path / "fast-bge-small-zh-v1.5"
    path.mkdir()
    (path / "model_optimized.onnx").write_bytes(b"x" * 1_000_001)
    assert embeddings._snapshot(model) is None
    for name in ("config", "tokenizer", "tokenizer_config", "special_tokens_map"):
        (path / (name + ".json")).write_text("{}")
    assert embeddings._snapshot(model) == path


def test_dense_and_case_results_keep_metadata_after_reload(monkeypatch):
    monkeypatch.setattr(embeddings, "is_embedder_ready", lambda: True)
    monkeypatch.setattr(vs, "embed_query", lambda query: [1, 0])
    store = vs.get_store()
    store.add_chunks([_chunk("a", "甲"), _chunk("b", "乙")], vectors=[[0, 1], [1, 0]])
    vs.reset_store()
    reopened = vs.get_store()
    assert reopened is not store
    for search in (reopened.search_dense, reopened.search_cases):
        first = search("模拟", top_k=1)[0]
        assert (first["id"], first["text"]) == ("b#0", "乙")


def test_bad_vector_count_does_not_partially_write():
    with pytest.raises(ValueError, match="数量不一致"):
        vs.get_store().add_chunks([_chunk("a", "甲")], vectors=[])
    assert not (settings.vector_store_dir / "vectors.npy").exists()


def test_embedding_dim_reads_actual_output(monkeypatch):
    monkeypatch.setattr(embeddings, "embed_query", lambda _: [0.0] * 512)
    assert embeddings.embedding_dim() == 512


def test_ingest_empty_and_failed_embeddings(tmp_path, monkeypatch):
    from app.services import ingest

    progress = Mock()
    assert ingest.ingest_documents(tmp_path, progress_cb=progress)["total_files"] == 0
    progress.assert_called_once_with(0, 0)
    (tmp_path / "sample.md").write_text("# 测试\n\n" + "用于模拟的法规内容。" * 30, encoding="utf-8")
    monkeypatch.setattr(ingest, "embed_texts", Mock(side_effect=RuntimeError("offline")))
    result = ingest.ingest_documents(tmp_path)
    assert result["errors"][0]["error"] == "offline"
    assert result["parsed_ok"] == 0 and result["parsed_fail"] == 1
    assert result["status_counts"] == {}


def test_newer_revision_with_same_status_sorts_first():
    assert vs._status_sort_key({"title": "2024年版"}) < vs._status_sort_key({"title": "2018年版"})


def test_empty_search_uses_single_lexical_pass(tool_client, monkeypatch):
    fallback = Mock(return_value=[])
    monkeypatch.setattr(lexical_kb, "lexical_search", fallback)
    monkeypatch.setattr("app.api.search_api.lexical_search", fallback)
    response = tool_client.get("/api/laws/search", params={"q": "模拟", "top_k": 5})
    assert response.json()["backend"] == "lexical"
    fallback.assert_called_once_with("模拟", top_k=5)
