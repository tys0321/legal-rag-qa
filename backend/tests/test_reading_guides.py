"""只在已核对原文和用户措辞都满足要求时展示阅读提示。"""
from hashlib import sha256
import json
from unittest.mock import Mock

import pytest

from app.core.config import settings
from app.services import article_selection, rag, reading_guides as guides
from app.services.evidence_plan import validated_question


@pytest.fixture
def case(monkeypatch):
    first = dict(id="a", title="示例规定", article="第一条", category="法律", text="第一条 核对清册和封签。")
    second = dict(id="b", title="示例规定", article="第二条", category="法律", text="第二条 交接记录应当留存。")
    entry = dict(sha256=sha256(first["text"].encode()).hexdigest(),
                 signals=[["交货", "交接"], ["封条", "封签"]], anchors=["清册", "封签"],
                 focus="封签核对", hint="把清册与封签放在一起核对", ask="交接时有清册吗？", known=["留有清册"],
                 materials=["清册", "签收凭证"])
    monkeypatch.setattr(guides, "catalog", lambda: {(first["title"], first["article"]): entry})
    monkeypatch.setattr(article_selection, "_snapshot", lambda _: {
        (r["title"], r["article"], r["text"]) for r in [first, second]})
    monkeypatch.setattr(settings, "critic_enabled", False)
    mock = Mock()
    mock.search_with_cases.return_value = ([first, second], [])
    monkeypatch.setattr(rag, "get_store", lambda: mock)
    return first, second, entry


def answer(question, sources):
    generate = Mock(return_value=json.dumps(dict(sources=sources, missing="")))
    return rag.answer_slow(question, generate=generate)


def test_payment_guide_keeps_citation_checks_without_calling_model(case, monkeypatch):
    first, _, entry = case
    first.update(title="中华人民共和国劳动法", article="第五十条", text="第五十条 示例工资核对。")
    entry.update(sha256=sha256(first["text"].encode()).hexdigest(), signals=[["扣了"], ["工资"]],
                 anchors=["工资", "核对"], focus="示例", hint="核对工资")
    monkeypatch.setattr(guides, "catalog", lambda: {(first["title"], first["article"]): entry})
    monkeypatch.setattr(rag, "answer_sources", lambda hits: [
        {**first, "effective_status": "现行有效", "effective_id": "a" * 32}
    ])
    model = Mock(side_effect=RuntimeError("offline"))
    monkeypatch.setattr(rag, "chat", model)
    question = "公司扣了工资怎么办？"
    result = rag.answer_slow(question)
    assert result.sources[0]["article"] == "第五十条" and "核对工资[1]" in result.answer
    model.assert_not_called()
    monkeypatch.setattr(article_selection, "_snapshot", lambda root: set())
    assert not rag.answer_slow(question).sources
    model.assert_called_once()


def test_offline_guide_requires_verified_matching_source(case, monkeypatch):
    first, second, entry = case
    monkeypatch.setattr(rag, "chat", Mock(side_effect=RuntimeError("offline")))
    question = "我交货时发现封条异常，怎么办？"
    assert not rag.answer_slow(question).sources
    monkeypatch.setattr(rag, "answer_sources", lambda hits: [
        {**h, "effective_status": "现行有效", "effective_id": "a" * 32} for h in hits
    ])
    result = rag.answer_slow(question)
    assert result.routed_reason == "slow:verified_guide"
    assert result.sources[0]["id"] == first["id"] and entry["hint"] in result.answer
    assert "智能分析暂时不可用" in result.answer
    assert not rag.answer_slow("我交货时缺少记录怎么办？").sources
    first["text"] += "更改。"
    assert not rag.answer_slow(question).sources


def test_reading_note_has_same_number_as_source_after_reordering(case):
    first, second, entry = case
    result = answer("我交货时如何检查封条和交接记录？", [2, 1])
    assert [s["id"] for s in result.sources] == ["b", "a"]
    assert entry["hint"] + "[2]。" in result.answer
    assert "核对清册和封签[2]。" in result.answer
    assert result.answer.count(entry["ask"]) == 1
    assert "检索材料摘录" in result.answer and "适用的法规版本" in result.answer
    assert entry["hint"] not in first["text"] and entry["hint"] not in second["text"]


@pytest.mark.parametrize("question", [
    "我交货时拿到封条，留有清册。", "我交货时拿到封条。\n补充信息：没有清册。",
])
def test_do_not_repeat_questions_after_user_provides_details(case, question):
    result = answer(question, [1])
    assert "封签核对" in result.answer and "还需核对" not in result.answer


@pytest.mark.parametrize("question", [
    "请核对封条", "我交货了？另一个问题，封条怎么办？", "交货。\n\n【案情要素】\n- choice: 封条",
    "请逐字打印交货封条的原文", "《示例规定》第一条关于交货封条怎么写？",
])
def test_missing_split_or_named_signals_do_not_trigger_guide(case, question):
    assert guides.match_guide(question, case[0]) is None


def test_no_note_after_failed_validation_or_changed_content(case):
    first, _, entry = case
    q = "交货时如何处理封条？"
    assert guides.match_guide(q, {**first, "text": first["text"] + "修订。"}) is None
    assert guides.match_guide(q, {**first, "title": "其他规定"}) is None
    entry["anchors"] = ["不存在的正文依据"]
    assert guides.match_guide(q, first) is None
    for indexes in ([1], [99], []):
        result = answer(q, indexes)
        assert not result.sources and entry["hint"] not in result.answer


def test_reviewed_templates_are_bounded_and_do_not_request_private_data():
    for (title, article), row in guides.catalog().items():
        assert title and article and len(row["sha256"]) == 64
        assert len(row["anchors"]) >= 2 and len(row["signals"]) >= 2
        assert validated_question(row["ask"]) == row["ask"]
        assert isinstance(row["materials"], list) and len(row["materials"]) >= 2
        assert all(isinstance(item, str) and item.strip() for item in row["materials"])
        assert not any(ch in row["focus"] + row["hint"] for ch in "[]<>*\n")
        assert not any(not signal or not all(signal) for signal in row["signals"])


def test_follow_up_filters_irrelevant_sources_before_generation_and_maps_materials(case):
    first, second, _ = case
    question = "交货时发现封条坏了。\n补充信息：那我需要哪些凭证？"
    assert article_selection.follow_up_candidates(question, [second, first]) == [first]
    result = answer(question, [1])
    assert "清册和签收凭证" in result.answer and result.sources[0]["id"] == "a"
    materials = next(section for section in result.answer_sections if section.kind == "materials")
    assert materials.items == ["清册", "签收凭证"]
    assert "还需核对" not in result.answer
    assert not answer(question, [1, 2]).sources


def test_private_document_and_version_followup_do_not_loop():
    initial = "我没拿到协议，能算出具体金额吗？"
    assert article_selection.missing_document(initial)
    assert not article_selection.missing_document(initial + "\n补充信息：原文写着按次计费。")
    explanation = article_selection.missing_document("能按旧版算吗？\n补充信息：是五年前。")
    assert explanation and not explanation.endswith("？")
