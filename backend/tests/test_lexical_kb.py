"""向量库为空时的词面检索兜底。"""
from __future__ import annotations

from app.core.config import PROJECT_ROOT, settings
from app.services.lexical_kb import lexical_search, load_docs


def test_eval_core_loads_and_hits_labor(monkeypatch) -> None:
    monkeypatch.setattr(settings, "kb_source_dir", PROJECT_ROOT / "data/kb/eval_core")
    docs = load_docs(force=True)
    assert len(docs) >= 5
    hits = lexical_search("公司拖欠工资，劳动合同怎么维权", top_k=5)
    assert hits
    blob = " ".join(h["title"] for h in hits)
    assert "劳动合同" in blob or "劳动" in blob


def test_switching_corpus_never_leaks_cached_demo_material(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "kb_source_dir", PROJECT_ROOT / "data/kb/eval_core")
    assert load_docs()
    monkeypatch.setattr(settings, "kb_source_dir", tmp_path)
    assert load_docs() == []
    monkeypatch.setattr(settings, "kb_source_dir", tmp_path / "missing")
    assert lexical_search("劳动合同") == []
