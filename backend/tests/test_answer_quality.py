"""时效标签、交叉引用、关键事实提取的独立单元测试，仅使用合成材料。"""
from unittest.mock import Mock

import pytest

from app.services import lexical_kb, rag, slots
from app.services.citation_verify import verify_answer
from app.services.critic import CriticResult
from app.services.effective import answer_sources, normalize_hit, status_for_index


def test_status_in_new_index_requires_evidence():
    value = status_for_index("试验规定", "第一条 测试内容。")
    assert value.status == "效力待核实"
    assert not value.evidence
    revised = status_for_index("试验规定（2020年修订）", "")
    assert revised.status == "已修订" and "版本" in revised.detail
    assert revised.evidence


def test_lexical_index_does_not_assume_validity(monkeypatch, tmp_path):
    (tmp_path / "示范.txt").write_text("第一条 此文件只用于本地测试。", encoding="utf-8")
    monkeypatch.setattr(lexical_kb, "_kb_roots", lambda: [tmp_path])
    monkeypatch.setattr(lexical_kb, "_CACHE", None)
    assert lexical_kb.load_docs()[0]["effective_status"] == "效力待核实"


@pytest.mark.parametrize("detail", ["未见失效信号", "自动推断", "待核实", "未核验", ""])
def test_false_positive_legacy_status_corrected_without_mutating_input(detail):
    hit = {"effective_status": "现行有效", "effective_detail": detail, "text": "虚构原文"}
    assert normalize_hit(hit)["effective_status"] == "效力待核实"
    assert hit["effective_status"] == "现行有效"


@pytest.mark.parametrize("status", ["停止执行", "废止", "已失效", "部分失效", "尚未施行", "尚未生效"])
def test_unusable_status_displayable_but_not_usable(status):
    hit = {"effective_status": status, "text": "虚构原文"}
    assert normalize_hit(hit)["effective_status"] == status
    assert answer_sources([hit]) == []


def test_missing_metadata_does_not_license_cross_reference_in_paragraph():
    source = {"title": "甲法", "text": "第五条 本文提及第十二条。"}
    assert verify_answer("《甲法》第5条规定了相关事项[1]。", [source], strict=True).ok
    assert not verify_answer("《甲法》第12条规定了相关事项[1]。", [source], strict=True).ok


def test_two_clauses_keep_correct_citations_and_wrong_law_rejected():
    hits = [
        {"title": "甲法", "article": "第一条"},
        {"title": "乙法", "article": "第一条"},
    ]
    text = "《乙法》第一条规定甲事项[2]，另见《甲法》第1条的规定[1]。"
    checked = verify_answer(text, hits, strict=True)
    assert checked.ok and checked.sources == hits[::-1]
    assert not verify_answer(text.replace("[2]", "[1]"), hits, strict=True).ok


def test_reject_uncited_article_even_with_a_different_valid_sentence():
    result = verify_answer("《甲法》第1条说明甲事项。另有其他情况[1]。", [
        {"title": "甲法", "article": "第一条"}
    ], strict=True)
    assert not result.ok


def test_uncertain_source_cannot_receive_high_confidence(monkeypatch):
    store = Mock()
    store.search_with_cases.return_value = [{"title": "乙例法", "text": "第一条 测试", "score": 99}], []
    monkeypatch.setattr(rag, "get_store", lambda: store)
    monkeypatch.setattr(rag, "chat", lambda *_args, **_kw: (
        '{"claims":[{"source":1,"quote":"第一条 测试","text":"示例测试分析"}]}'
    ))
    monkeypatch.setattr(rag, "self_critic", lambda *a: CriticResult())
    result = rag.answer_slow("告诉我测试规则")
    assert result.sources and result.confidence != "high"


@pytest.mark.parametrize(("scene", "question", "expected"), [
    ("消费维权", "我网购假货，实付600元，要求赔偿。", ["proof"]),
    ("消费维权", "我网购了假货，有购物凭证，要求赔偿3000元。", ["product"]),
    ("消费维权", "我网购假货，实付400元，有订单。", ["demand"]),
    ("交通事故", "我被撞了，无人受伤，不清楚谁负责。", ["liability"]),
    ("交通事故", "交警认定对方全责，不清楚是否有人受伤。", ["injury"]),
    ("交通事故", "我认为对方全责，无人受伤。", ["liability"]),
    ("行政诉讼", "我上周收到行政处罚。", []),
    ("行政诉讼", "我收到行政许可被拒通知。", ["timeline"]),
])
def test_prompt_targets_only_unresolved_facts(scene, question, expected):
    filled = slots.extract_known_slots(scene, question)
    assert [s["key"] for s in slots.missing_slots(scene, filled)] == expected


def test_follow_up_combines_multiple_facts_in_one_reply():
    initial = slots.extract_known_slots("消费维权", "我希望退款")
    updated = slots.update_slots("消费维权", "实付600元，保留了购物小票。", initial, waiting=True)
    assert not slots.missing_slots("消费维权", updated)
    assert updated["product"] == "600元" and updated["demand"] == "退款"


def test_traffic_choice_does_not_assert_full_liability_when_option_is_ambiguous():
    result = slots.update_slots("交通事故", "B. 对方全责或主责", {}, waiting=True)
    assert result["liability"] == "对方全责或主责"


@pytest.mark.parametrize(("source", "citation", "valid"), [
    ("第十条之一", "第10条之1", True),
    ("第10条之2", "第十条之二", True),
    ("第十条", "第十条之一", False),
    ("第十条之一", "第十条", False),
    ("第十条之一", "第十条之二", False),
])
def test_subarticle_is_a_distinct_locator(source, citation, valid):
    hit = {"title": "甲法", "article": source, "text": f"{source} 本文参见第十条之二。"}
    result = verify_answer(f"《甲法》{citation}规定[1]。", [hit], strict=True)
    assert result.ok is valid
    assert bool(result.sources) is valid


def test_subarticle_survives_ingestion_and_no_cross_reference_is_indexed(monkeypatch, tmp_path):
    from app.services.chunker import ParsedDoc, chunk_document

    text = "第十条之一 本文参见第十条之二。"
    doc = ParsedDoc(doc_id="doc", title="甲法", category="法律", paragraphs=[text], page_of_para=[1])
    assert [chunk.article for chunk in chunk_document(doc)] == ["第十条之一"]
    (tmp_path / "甲法.txt").write_text(text, encoding="utf-8")
    monkeypatch.setattr(lexical_kb, "_kb_roots", lambda: [tmp_path])
    monkeypatch.setattr(lexical_kb, "_CACHE", None)
    assert [row["article"] for row in lexical_kb.load_docs()] == ["第十条之一"]
    old = {"title": "甲法", "article": "第十条", "text": text}
    assert not verify_answer("《甲法》第十条[1]", [old], strict=True).ok
    assert verify_answer("《甲法》第10条之1[1]", [old], strict=True).ok
    assert normalize_hit(old)["article"] == "第十条之一"


def test_subarticle_precision_search_and_chat_rejection(monkeypatch, tmp_path):
    from app.repositories.vector_store import VectorStore

    store = VectorStore(tmp_path)
    base = dict(title="甲例法", doc_id="doc", category="法律", page=1, article="第十条")
    store._metas = [
        dict(base, text="第十条 正文参见第十条之一。"),
        dict(base, text="第十条之一 正文参见第十条之二。"),
    ]
    store._ids = ["base", "sub"]
    assert [h["id"] for h in store._search_by_article("第10条", 2)] == ["base"]
    matches = store._search_by_article("第10条之1", 2)
    assert [h["id"] for h in matches] == ["sub"]
    assert not store._search_by_article("第10条之2", 2)
    monkeypatch.setattr(store, "search_with_cases", Mock(return_value=(matches, [])))
    monkeypatch.setattr(rag, "get_store", lambda: store)
    monkeypatch.setattr(rag, "chat", Mock(return_value=(
        '{"claims":[{"source":1,"quote":"第十条之一 正文","text":"《甲例法》第十条之二规定正文"}]}'
    )))
    monkeypatch.setattr(rag, "self_critic", Mock(return_value=CriticResult()))
    answer = rag.answer_slow("第十条之一规定了什么？")
    assert answer.routed_reason == "slow:unverified"
    assert not answer.sources and answer.confidence == "low"
