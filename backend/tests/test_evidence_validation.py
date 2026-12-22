"""证据计划的解析、句内条件与二次复核回归。"""
import json
from unittest.mock import Mock

import pytest

from app.core.config import settings
from app.services import llm, rag
from app.services.evidence_plan import PlanError, parse_plan, render_plan, validated_question


def draft(quote="登记交接时间", text="双方登记交接时间"):
    return {"claims": [{"source": 1, "quote": quote, "text": text}], "follow_up": ""}


@pytest.mark.parametrize("raw", [
    "双方登记交接时间[1]。",
    '{"claims":[], "claims":[]}',
    '{"claims":[], "answer":"不能绕过逐句验证"}',
    '说明文字 {"claims":[]}',
    '{"claims":[]}\n任意附加说明',
    '{"claims":[{"source":1,"source":2,"text":"登记交接时间","quote":"登记交接时间"}]}',
    '[]',
])
def test_only_one_complete_plan_is_accepted(raw):
    with pytest.raises(PlanError):
        parse_plan(raw)


@pytest.mark.parametrize("passage,quote,text,code", [
    ("超过三日后才可申请补录。", "可申请补录", "可以申请补录", "omitted_quantity"),
    ("不得转交他人。", "转交他人", "可以转交他人", "omitted_condition"),
    ("应在三日内登记。", "应在三日内登记", "应在三年内登记", "unsupported_number"),
    ("双方可登记交接时间。", "可登记交接时间", "双方必须登记交接时间", "unsupported_assertion"),
    ("双方可登记交接时间。", "可登记交接时间", "所有款项可退回", "unrelated_quote"),
    ("应在三日内登记。其他事项另办。", "其他事项另办", "其他事项三日内另办", "unsupported_number"),
    ("双方可登记交接时间。", "登记交接时间", "双方登记交接时间［１］", "invalid_claim"),
])
def test_quote_must_support_key_constraints(passage, quote, text, code):
    plan = parse_plan(json.dumps(draft(quote, text)))
    with pytest.raises(PlanError, match=code):
        render_plan(plan, [{"title": "甲法", "text": passage}], [passage])


def test_earlier_sentence_does_not_add_an_unrelated_time_limit():
    passage = "应在三日内登记。其他事项另办。"
    plan = parse_plan(json.dumps(draft("其他事项另办", "其他事项另办")))
    result = render_plan(plan, [{"title": "甲法", "text": passage}], [passage])
    assert result.answer == "其他事项另办[1]。"


@pytest.mark.parametrize("value", [
    "能告知您的手机号码吗？", "请填写身份证号码？", "依据第一条约定，您有权退货吗？",
    "这是事实[2]吗？", "请回复。能提供收据吗？", "请访问 https://example.org 吗？",
])
def test_only_uncited_fact_questions_are_displayable(value):
    assert not validated_question(value)


@pytest.fixture
def ask(monkeypatch):
    row = {"title": "甲法", "article": "第一条", "text": "第一条 双方登记交接时间。另记封签编号。"}
    store = Mock()
    store.search_with_cases.return_value = ([row], [])
    monkeypatch.setattr(rag, "get_store", lambda: store)
    monkeypatch.setattr(settings, "critic_enabled", False)

    def run(plan):
        return rag.answer_slow("如何登记和核对封签编号？", generate=Mock(return_value=json.dumps(plan)))

    return run


def test_hidden_tail_cannot_be_cited(ask, monkeypatch):
    monkeypatch.setattr(settings, "context_snip_chars", 14)
    result = ask(draft("另记封签编号", "另记封签编号"))
    assert not result.sources and result.critic_issues == ["quote_mismatch"]


def test_bad_follow_up_is_removed_without_losing_good_answer(ask):
    result = ask({**draft(), "follow_up": "请提供身份证号码？"})
    assert result.sources and "交接时间[1]" in result.answer
    assert "身份证" not in result.answer and "follow_up_removed" in result.critic_issues


@pytest.mark.parametrize("review", [
    {"ok": False}, {"ok": "false"}, {"ok": False, "revised_answer": "修订稿[1]"},
    {"ok": True, "issues": ["unsupported_claim"]}, {"ok": True, "strip_citations": ["[1]"]},
    {"ok": False, "revised_answer": draft("凭空添加材料", "凭空添加材料")},
    {"ok": False, "revised_answer": {"claims": []}},
])
def test_critic_cannot_introduce_unchecked_text(ask, monkeypatch, review):
    monkeypatch.setattr(settings, "critic_enabled", True)
    monkeypatch.setattr(llm, "chat", Mock(return_value=json.dumps(review)))
    result = ask(draft())
    assert not result.sources and result.routed_reason == "slow:unverified"


def test_verified_critic_plan_replaces_first_draft(ask, monkeypatch):
    monkeypatch.setattr(settings, "critic_enabled", True)
    revised = {"ok": False, "revised_answer": draft("另记封签编号", "另记封签编号")}
    monkeypatch.setattr(llm, "chat", Mock(return_value=json.dumps(revised)))
    result = ask(draft())
    assert result.sources and "另记封签编号[1]" in result.answer and "交接时间" not in result.answer


def test_default_excerpt_restores_qualifying_clause_and_omits_model_paraphrase():
    phrase = "仓库管理员应当登记交接时间"
    source = f"封签完好时，{phrase}。其他情形另行处理。"
    plan = parse_plan(json.dumps(draft(phrase, "所有交接都应登记交接时间")))
    result = render_plan(plan, [{"title": "甲法", "text": source}], [source], "如何登记交接时间？", extractive=True)
    assert result.answer == f"封签完好时，{phrase}[1]。"


@pytest.mark.parametrize(("question", "issue"), [
    ("押金怎么退？", "weak_question_match"),
    ("甲法和乙法各有规定，请概括《甲法》第二条。", "target_mismatch"),
])
def test_real_quote_must_match_current_request(question, issue):
    source = "第一条 双方登记交接时间。"
    plan = parse_plan(json.dumps(draft()))
    with pytest.raises(PlanError, match=issue):
        render_plan(plan, [{"title": "甲法", "article": "第一条", "text": source}],
                    [source], question, extractive=True)


def test_critic_acceptance_allows_summary(ask, monkeypatch):
    monkeypatch.setattr(settings, "critic_enabled", True)
    monkeypatch.setattr(llm, "chat", Mock(return_value='{"ok":true,"issues":[]}'))
    result = ask(draft(text="交接时间由双方登记"))
    assert result.answer.startswith("交接时间由双方登记[1]。")


def test_truncated_or_unsafe_excerpts_are_not_displayed():
    for excerpt in ("双方登记交接时间，具体情况…", "双方登记交接时间[9]。"):
        with pytest.raises(PlanError):
            render_plan(parse_plan(json.dumps(draft())), [{"title": "甲法", "text": excerpt}],
                        [excerpt], extractive=True)
