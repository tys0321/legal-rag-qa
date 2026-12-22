"""RAG 引用解析与回答结构测试。"""
from __future__ import annotations

from app.services.rag import _build_context, _extract_citations


def test_extract_citations_dedup_ordered() -> None:
    answer = "根据[3]和[1]以及[3]的规定，同时参考[2]。"
    assert _extract_citations(answer) == [3, 1, 2]


def test_extract_citations_empty() -> None:
    assert _extract_citations("没有引用标注的回答") == []


def test_build_context_numbering() -> None:
    sources = [
        {"title": "宪法", "article": "第三十五条", "page": 3, "text": "公民有言论自由"},
        {"title": "劳动法", "article": "", "page": 0, "text": "劳动者享有平等就业权"},
    ]
    ctx = _build_context(sources)
    assert "[1] 来源：《宪法》第三十五条 第3页" in ctx
    assert "[2] 来源：《劳动法》" in ctx
    assert "公民有言论自由" in ctx


def test_explicit_local_article_request_returns_verbatim_excerpt_without_status_claim(monkeypatch, tmp_path) -> None:
    from app.core.config import settings
    from app.services import rag

    class EmptyStore:
        def search_with_cases(self, *args, **kwargs):
            return [], []

    source = {
        "id": "local:1", "doc_id": "个人信息保护法.docx", "title": "中华人民共和国个人信息保护法",
        "category": "法律", "article": "第十三条", "page": 0,
        "text": "第十三条　符合下列情形之一的，个人信息处理者方可处理个人信息。",
        "score": 1.0, "match": "local_fts", "effective_status": "效力待核实",
        "effective_detail": "未核对官方现行文本",
    }
    monkeypatch.setattr(settings, "library_db", tmp_path / "laws.sqlite3")
    monkeypatch.setattr(rag, "get_store", lambda: EmptyStore())
    monkeypatch.setattr(rag, "supplement", lambda *args, **kwargs: [source])

    result = rag.answer_slow("《个人信息保护法》第13条原文是什么？")

    assert result.routed_reason == "slow:exact_local_excerpt"
    assert "第十三条　符合下列情形之一的" in result.answer
    assert "效力和适用版本尚未核验" in result.answer
    assert result.sources[0]["article"] == "第十三条"
    assert result.confidence == "low"
