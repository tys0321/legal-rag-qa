"""通过等价性和调用次数回归，不给不同硬件设置耗时门槛。"""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock, patch

import pytest
from rank_bm25 import BM25Okapi

from app.core.config import settings
from app.repositories import vector_store as vs
from app.services import embeddings, ingest
from app.services.bm25_index import Bm25Index, tokenize
from app.services.chunker import Chunk


def test_sparse_scores_match_okapi_including_repeats_and_ties():
    texts = ["甲方支付", "甲方支付", "乙方退货", "双方退货", "甲方赔偿", "甲方支付支付", "双方约定"]
    metas = [dict(doc_id=str(i), title="协议", article=f"第{i+1}条", category="演示", text=t)
             for i, t in enumerate(texts)]
    ids = [m["doc_id"] for m in metas]
    index = Bm25Index(ids, metas)
    reference = BM25Okapi([tokenize(f"{m['title']} {m['article']} {m['text']}") for m in metas])
    for q in ("协议", "支付 支付", "第三条", "甲方赔偿", "乙方", "未知", "", "!!!"):
        scores = reference.get_scores(tokenize(q))
        order = sorted((i for i, score in enumerate(scores) if score > 0), key=lambda i: -scores[i])
        for limit in (1, 2, 20):
            assert [(h["id"], h["score"]) for h in index.search(q, limit)] == [
                (ids[i], round(float(scores[i]), 4)) for i in order[:limit]
            ]
    assert not Bm25Index([], []).search("空")


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "rerank_mode", "heuristic")
    monkeypatch.setattr(embeddings, "is_embedder_ready", lambda: True)
    obj = vs.VectorStore(tmp_path / "index")
    monkeypatch.setattr(ingest, "get_store", lambda: obj)
    return obj


def test_search_with_cases_embeds_only_once(store, monkeypatch):
    store.add_chunks([Chunk("模拟材料", "a", "甲法", "法律"),
                      Chunk("模拟判例", "b", "乙案", "案例")], [[1, 0], [1, 1]])
    embed = Mock(return_value=[1, 0])
    monkeypatch.setattr(vs, "embed_query", embed)
    hits, cases = store.search_with_cases("模拟", 2, 0, 2)
    embed.assert_called_once_with("模拟")
    assert {h["doc_id"] for h in hits} == {"a", "b"}
    assert [h["doc_id"] for h in cases] == ["b"]
    assert not store._matrix.flags.writeable


def test_concurrent_readers_pin_one_version_across_update(store, monkeypatch):
    entered, resume = Event(), Event()

    def paused(query):
        entered.set()
        assert resume.wait(10)
        return [1, 0]

    def add(key):
        store.add_chunks([Chunk("第一条 内容", key, "甲法", "案例", article="第一条")], [[1, 0]])

    def search():
        return store.search_with_cases("甲法第一条", 1, 0, 1)

    monkeypatch.setattr(vs, "embed_query", paused)
    add("old")
    with ThreadPoolExecutor(max_workers=4) as pool:
        future = pool.submit(search)
        try:
            assert entered.wait(5)
            assert store.remove_doc("old") == 1
            add("new")
        finally:
            resume.set()
        for group in future.result(timeout=5):
            assert [h["doc_id"] for h in group] == ["old"]
        for result in pool.map(lambda _: search(), range(16)):
            for group in result:
                assert [h["doc_id"] for h in group] == ["new"]


@pytest.fixture
def kb(tmp_path, monkeypatch):
    path = tmp_path / "kb"
    path.mkdir()
    for i in range(3):
        (path / f"文档{i}.md").write_text(f"第一条 这是用于测试入库的模拟文本编号{i}。", encoding="utf-8")
    monkeypatch.setattr(ingest, "embed_texts", lambda texts: [[1, 0] for _ in texts])
    return path


@pytest.mark.parametrize("batch_size,expected", [(1024, 1), (1, 3)])
def test_ingest_commits_only_nonempty_batches(store, kb, batch_size, expected, monkeypatch):
    monkeypatch.setattr(ingest, "status_for_index", lambda title, *_: Mock(status=title, detail="", evidence=[]))
    with patch.object(store, "_commit", wraps=store._commit) as commit:
        stats = ingest.ingest_documents(kb, batch_chunks=batch_size)
        assert stats["chunks_added"] == stats["parsed_ok"] == 3
        assert stats["status_counts"] == {f"文档{i}": 1 for i in range(3)}
        assert all(row["title"] == row["effective_status"] for row in store._metas)
        assert ingest.ingest_documents(kb)["chunks_skipped"] == 3
        assert commit.call_count == expected


def test_failed_batch_is_not_counted_as_saved(store, kb, monkeypatch):
    monkeypatch.setattr(store, "_commit", Mock(side_effect=OSError("磁盘写入失败")))
    stats = ingest.ingest_documents(kb)
    assert stats["parsed_fail"] == len(stats["errors"]) == 3
    assert stats["parsed_ok"] == stats["chunks_added"] == 0
    assert not stats["status_counts"] and not store.stats()["docs"]


def test_embedding_failure_is_local_to_one_document(store, kb, monkeypatch):
    monkeypatch.setattr(ingest, "embed_texts", Mock(side_effect=[[[1, 0]], ValueError("失败"), [[0, 1]]]))
    stats = ingest.ingest_documents(kb)
    assert stats["parsed_ok"] == stats["chunks_added"] == 2
    assert stats["parsed_fail"] == 1 and "文档1" in stats["errors"][0]["file"]
