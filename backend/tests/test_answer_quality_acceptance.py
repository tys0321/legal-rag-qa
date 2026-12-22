"""法规效力、出处与补充事实的离线回归。仅用虚构法条，不访问真实模型或知识库。"""
import json
from unittest.mock import Mock

import pytest

from app.core.errors import AppError
from app.schemas.matter import AnalysisRequest
from app.services import chat_service, personal_analysis, rag
from app.services.critic import CriticResult
from .test_product_acceptance import consultation, hits, sessions


def law(name="甲例法", article="第十二条", text="只能用于测试的虚构条款。", **kwargs):
    return {
        "id": name + article, "doc_id": name, "category": "法律", "score": 0.98,
        "title": name, "article": article, "text": text, **kwargs,
    }


@pytest.fixture(params=["chat", "report"])
def channel(request, monkeypatch):
    module = rag if request.param == "chat" else personal_analysis
    store = Mock()
    model = Mock()
    monkeypatch.setattr(module, "get_store", lambda: store)
    monkeypatch.setattr(module, "chat", model)
    monkeypatch.setattr(module.settings, "rerank_mode", "heuristic")
    monkeypatch.setattr(rag, "self_critic", Mock(return_value=CriticResult()))

    def run(sources, answer="请核对此条[1]。", question="我想核对一下示范条款的适用条件。", *, claims=None):
        """报告仍使用带编号的正文，咨询通过逐句证据计划生成相同引用。"""
        store.search.return_value = sources
        store.search_with_cases.return_value = sources, []
        if module is rag:
            if claims is None:
                claims = [(1, "用于测试的虚构条款", "这是一条虚构条款")]
            model.return_value = json.dumps({"claims": [
                {"source": number, "quote": quote, "text": text} for number, quote, text in claims
            ]}, ensure_ascii=False)
            result = rag.answer_slow(question)
            if not result.sources:
                assert result.confidence == "low"
                assert result.answer != answer
                return None
            return result.message_metadata()["sources"]
        model.return_value = json.dumps({
            "facts": "用户的陈述", "gaps": "待核实", "analysis": answer, "actions": "进一步核对",
        }, ensure_ascii=False)
        try:
            result = personal_analysis.generate(AnalysisRequest(text=question, consent=True))
        except AppError as exc:
            assert exc.status_code == 422
            return None
        return result["sources"]

    return run, model


@pytest.mark.parametrize("status", ["已废止", "已失效", "部分失效", "尚未生效"])
def test_only_unusable_sources_skip_model(channel, status):
    run, model = channel
    assert run([law(effective_status=status)]) is None
    model.assert_not_called()


def test_filter_before_numbering_the_prompt_and_answer(channel):
    run, model = channel
    removed = law("旧例法", text="旧版材料不应进提示词", effective_status="已废止")
    kept = law(text="用来核对的新版本片段")
    result = run([removed, kept], "参照《甲例法》第12条可核对[1]。",
                 claims=[(1, "用来核对的新版本片段", "参照《甲例法》第12条可核对新版本")])
    assert [item["id"] for item in result] == [kept["id"]]
    assert "旧版材料不应进提示词" not in str(model.call_args)
    assert "用来核对的新版本片段" in str(model.call_args)


@pytest.mark.parametrize("effect", [
    {}, {"effective_status": "未知"}, {"effective_status": "现行有效"},
    {"effective_status": "现行有效", "effective_detail": "版本信息", "match": "lexical"},
    {"effective_status": "现行有效", "effective_detail": "未检测到失效或修订标记"},
])
def test_heuristic_or_missing_status_not_displayed_as_verified(channel, effect):
    run, model = channel
    source = run([law(**effect)])[0]
    assert source["effective_status"] == "效力待核实"
    assert "效力待核实" in str(model.call_args)


def test_revised_item_must_signal_which_version_applies(channel):
    run, _ = channel
    source = run([law(effective_status="已修订")])[0]
    assert source["effective_status"] == "已修订"
    assert "版本" in source["effective_detail"]


def test_explicit_effectiveness_confirmation_is_preserved(channel):
    run, _ = channel
    original = law(effective_status="现行有效", effective_detail="校订记录：对照发布原文，2026-01-01")
    result = run([original])[0]
    assert result["effective_status"] == "现行有效"
    assert result["effective_detail"] == original["effective_detail"]


def test_title_explicitly_marked_repealed_is_not_usable(channel):
    run, model = channel
    assert run([law("示范法（已废止）", effective_status="现行有效")]) is None
    model.assert_not_called()


@pytest.mark.parametrize(("answer", "claims"), [
    ("这是没有依据的确定结论。", [(None, "虚构条款", "这是虚构条款")]),
    ("没有有效依据[9]。", [(9, "虚构条款", "这是虚构条款")]),
    ("《甲例法》第十二条规定了本事项[2]。", [(2, "虚构条款", "《甲例法》第十二条是虚构条款")]),
    ("按照第十三条规定，可以参考[1]。", [(1, "虚构条款", "第十三条是虚构条款")]),
    ("第一点有依据[1]。第二点引用了不存在的条款《乙例法》第十三条[2]。", [
        (1, "虚构条款", "这是虚构条款"), (2, "虚构条款", "《乙例法》第十三条是虚构条款"),
    ]),
])
def test_uncited_or_inconsistent_claims_do_not_pass(channel, answer, claims):
    run, _ = channel
    assert run([law(), law("乙例法")], answer, claims=claims) is None


def test_independent_sentences_keep_their_own_citation_numbers(channel):
    run, _ = channel
    first, second = law(), law("乙例法")
    result = run([first, second], "《乙例法》第12条说明情形甲[2]。《甲例法》第十二条说明情形乙[1]。",
                 claims=[(2, "虚构条款", "《乙例法》第12条是虚构条款"),
                         (1, "虚构条款", "《甲例法》第十二条是虚构条款")])
    assert [item["id"] for item in result] == [second["id"], first["id"]]


@pytest.mark.parametrize("answer", [
    "《乙例法》规定本事项[1]。",
    "《甲例法（2016年修订）》第十二条规定本事项[1]。",
    "《甲例法》（2016年修订）第十二条规定本事项[1]。",
    "该法现行有效[1]。",
    "请核对材料[1]。对方必须赔偿。",
    "请核对材料[1]。诉讼时效为十年。",
])
def test_reject_unsupported_claim_after_valid_reference(channel, answer):
    run, _ = channel
    claims = [(1, "虚构条款", "虚构条款中" + answer.split("[")[0])]
    if "。" in answer.rstrip("。"):
        claims.append((None, "虚构条款", answer.split("。")[1]))
    assert run([law("甲例法（2020年修订）")], answer, claims=claims) is None


@pytest.mark.parametrize("answer", [
    "《甲例法(2020年修订)》第12条规定了本事项[1]。请核对适用版本。",
    "请核对《甲例法》的原文[1]。对方是否必须赔偿？",
    "请核对《甲例法》的原文[1]。尚无法判断该法是否现行有效。",
])
def test_keep_requests_for_clarification_and_matching_versions(channel, answer):
    run, _ = channel
    assert run([law("甲例法（2020年修订）")], answer,
               claims=[(1, "虚构条款", answer.split("[")[0] + "的虚构条款")])


def test_confirmed_version_may_be_described_as_current(channel):
    run, _ = channel
    assert run([law(effective_status="现行有效", effective_detail="人工核对发布原文")], "该法现行有效[1]。",
               claims=[(1, "虚构条款", "该法现行有效，包含虚构条款")])


@pytest.mark.parametrize("request_text", [
    "请逐字列出《乙例法》第十二条。",
    "请告诉我《甲例法》第十二条之一的原文。",
    "请逐字列出《甲例法》（2018年修订）第十二条。",
    "请逐字列出《甲例法》第十二条和《乙例法》第十三条。",
    "请给出《甲例法》第十二条、第十三条的原文。",
])
def test_explicit_excerpt_lookup_requires_requested_authority(channel, request_text):
    run, model = channel
    assert run([law("甲例法（2020年修订）")], question=request_text) is None
    model.assert_not_called()


def test_explicit_excerpt_lookup_filters_same_number_before_generation(channel):
    run, model = channel
    result = run([law("乙例法"), law()], question="请给出《甲例法》第12条的原文。")
    assert [src["title"] for src in result] == ["甲例法"]
    assert "乙例法" not in str(model.call_args)


@pytest.mark.parametrize(("initial", "key", "reply"), [
    ("我网购假货花了2600元，想退款。", "proof", "有购物凭证 / 聊天记录"),
    ("交通事故对方全责，我该怎么办？", "injury", "仅财产损失"),
    ("政府信息公开申请被拒绝，我该怎么办？", "timeline", "三天前"),
])
def test_only_missing_fact_is_asked_and_answered_once(consultation, initial, key, reply):
    service, answer = consultation
    result, sid, _ = service.ask(initial, None, 1)
    assert [slot["key"] for slot in result.need_slots] == [key]
    answer.assert_not_called()
    final, _, _ = chat_service.ChatService(service.sessions).ask(reply, sid, 1)
    assert not final.waiting_for_slot
    answer.assert_called_once()
    assert initial in answer.call_args.args[0]


@pytest.mark.parametrize("statement", [
    "三天前我的政府信息公开申请被拒绝，怎么办？",
    "我网购假货花了2600元，有购物凭证，希望退款。",
    "我发生了交通事故，对方全责，仅财产损失，怎么办？",
])
def test_no_interruption_when_all_required_facts_present(consultation, statement):
    service, answer = consultation
    result, _, _ = service.ask(statement, None, 1)
    assert not result.waiting_for_slot
    answer.assert_called_once()
