"""Audit controls must not turn title-only or historical matches into current law."""
from datetime import date
import json
from unittest.mock import Mock

from app.core.config import settings
from app.services import article_selection, effective, law_validity, rag


def test_archive_review_only_restricts_local_material(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "library_db", tmp_path / "laws.sqlite3")
    monkeypatch.setattr(law_validity, "today", lambda: date(2026, 12, 22))
    directory = tmp_path / "review"
    directory.mkdir()
    doc = "法律/示例法.docx"
    hit = dict(title="示例法", category="法律", doc_id=doc, id="local:12",
               article="第一条", text="第一条 示例。", match="local_fts")
    record = dict(checked="2026-12-22", blocked={doc: "同名版本均已废止"})
    path = directory / "restrictions.json"
    path.write_text(json.dumps(record), "utf8")
    flagged = effective.normalize_hit(hit)
    assert flagged["effective_status"] == "版本受限"
    assert "同名版本均已废止" in flagged["effective_detail"]
    assert not effective.answer_sources([flagged])
    other = effective.answer_sources([{**hit, "doc_id": "法律/另一份.docx"}])
    assert other[0]["effective_status"] == "效力待核实"
    assert not law_validity.archive_warning({**hit, "id": "vector-01"})
    path.write_text("{}", "utf8")
    law_validity._restrictions.cache_clear()
    assert not effective.answer_sources([hit])


def test_single_verified_article_uses_complete_text_without_model(monkeypatch):
    text = "第一条 " + "核对原件。" * 100 + "最后一个条件。"
    source = dict(title="示例法", category="法律", article="第一条", text=text, score=1.0,
                  id="1", doc_id="example", effective_status="现行有效", effective_id="a" * 32)
    store = Mock()
    store.search_with_cases.return_value = ([source], [])
    monkeypatch.setattr(rag, "get_store", lambda: store)
    monkeypatch.setattr(rag, "answer_sources", lambda hits: hits)
    monkeypatch.setattr(article_selection, "_snapshot", lambda _: {("示例法", "第一条", text)})
    monkeypatch.setattr(settings, "critic_enabled", False)
    monkeypatch.setattr(settings, "context_snip_chars", 80)
    model = Mock(return_value="")
    monkeypatch.setattr(rag, "chat", model)
    result = rag.answer_slow("请给出《示例法》第1条原文。")
    assert result.routed_reason == "slow:verified_excerpt"
    assert "最后一个条件" in result.answer and result.sources[0]["text"] == text
    assert not rag.answer_slow("请给出《示例法》第2条原文。").sources
    assert not rag.answer_slow("请给出2015年《示例法》第1条原文。").sources
    model.assert_not_called()
