"""真实生成复测暴露的问题，使用虚构法名和日期重现。"""
from unittest.mock import Mock

import pytest

from app.core.config import settings
from app.services import rag
from app.services.citation_verify import verify_answer


def test_effective_date_requires_same_sentence_evidence():
    hits = [{"title": "甲法", "text": "本法自2090年1月1日起施行。"}]
    for text in ("《甲法》生效日期2091年1月1日。", "《甲法》自2091年1月1日起施行[1]。"):
        assert "unconfirmed_effective_date" in verify_answer(text, hits, strict=True).issues
    assert verify_answer("《甲法》自2090年1月1日起施行[1]。", hits, strict=True).ok
    assert verify_answer("用户称合同生效日期为2091年1月1日。", hits, strict=True).ok


def test_consecutive_articles_require_the_same_implicit_law():
    hits = [{"title": "甲法", "article": "第一条"}, {"title": "乙法", "article": "第二条"}]
    assert not verify_answer("《甲法》第一条[1]和第二条[2]。", hits, strict=True).ok
    assert verify_answer("《甲法》第一条[1]和《乙法》第二条[2]。", hits, strict=True).ok
    hits[1]["title"] = "甲法"
    assert verify_answer("《甲法》第一条[1]、第二条[2]。", hits, strict=True).ok


@pytest.mark.parametrize("text,reason", [
    ('{"claims":[]}', "slow:insufficient"),
    ('{"claims":[{"source":1,"quote":"模拟内容","text":"检索材料中无直接相关法条"}]}', "slow:unverified"),
    ('{"claims":[{"source":1,"quote":"模拟内容","text":"《乙法》第一条模拟内容"}]}', "slow:unverified"),
])
def test_failed_grounding_hides_unrelated_sources_and_cases(text, reason, monkeypatch):
    store = Mock()
    store.search_with_cases.return_value = (
        [{"title": "甲法", "article": "第一条", "text": "第一条 模拟内容"}], [{"title": "案例"}],
    )
    monkeypatch.setattr(rag, "get_store", lambda: store)
    monkeypatch.setattr(settings, "critic_enabled", False)
    result = rag.answer_slow("模拟问题", generate=lambda *a, **kw: text)
    assert result.routed_reason == reason and result.confidence == "low"
    assert not result.sources and not result.related_cases
    if reason == "slow:unverified":
        assert result.critic_issues[0] in ("invalid_claim", "law_mismatch", "citation_mismatch", "no_verified_source")
