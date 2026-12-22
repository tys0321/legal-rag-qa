"""智能追问与引用边界测试。会话、数据库、检索、模型均在内存中替代。"""
from unittest.mock import Mock

import pytest

from app.schemas.lead import LeadCreateRequest
from app.services import chat_service, contract_review, rag, slots
from app.services.citation_verify import verify_answer
from app.services.risk import classify_risk


@pytest.fixture
def conversation(monkeypatch):
    rows, state = [], {}
    sessions = Mock()
    sessions.create.return_value = "sample"
    sessions.get.return_value = {"id": "sample"}
    sessions.messages.side_effect = lambda *args: list(rows)

    def append(sid, role, content, uid, *, metadata=None):
        rows.append(dict(role=role, content=content, metadata=metadata))
        return len(rows)

    sessions.append.side_effect = append
    monkeypatch.setattr(slots, "get_session_slots", lambda sid: state)
    monkeypatch.setattr(slots, "save_session_slots",
                        lambda sid, scene, slots: state.update(scene=scene, slots=slots))
    model = Mock(side_effect=lambda *_: rag.RagResult(answer="示例答复"))
    monkeypatch.setattr(chat_service, "answer", model)
    monkeypatch.setattr(chat_service.settings, "slot_guidance_enabled", True)
    monkeypatch.setattr(chat_service.settings, "risk_l2_amount_yuan", 500000)
    service = chat_service.ChatService(sessions)

    def ask(text, **kwargs):
        return service.ask(text, "sample" if rows else None, 1, **kwargs)[0]

    return ask, model


def test_multiple_facts_and_corrected_wage(conversation):
    ask, model = conversation
    result = ask("我在公司工作了三年，签了合同，月薪8000，公司突然把我辞退了。")
    assert not result.waiting_for_slot
    assert "hire_date: 三年" in model.call_args.args[0]
    assert not ask("更正一下，月薪9000").waiting_for_slot
    question, history = model.call_args.args
    assert "monthly_wage: 9000" in question
    assert all(set(m) == {"role", "content"} for m in history)


def test_arrears_duration_is_not_tenure(conversation):
    ask, model = conversation
    result = ask("公司拖欠我两个月工资怎么办？")
    assert [s["key"] for s in result.need_slots] == ["has_contract"]
    assert not ask("A. 已签订书面劳动合同").waiting_for_slot
    q = model.call_args.args[0]
    assert "拖欠我两个月工资" in q and "hire_date" not in q
    assert "_start" not in q and "_waiting" not in q


def test_rent_facts_and_skip_do_not_restart(conversation):
    ask, model = conversation
    prompt = ask("房东不退我押金，该怎么办？")
    assert [s["key"] for s in prompt.need_slots] == ["has_lease"]
    ask("请根据已有信息直接分析", skip_slots=True)
    assert "房东不退我押金" in model.call_args.args[0]
    assert "has_lease" not in model.call_args.args[0]
    assert not ask("那还需要哪些材料？").waiting_for_slot


def test_rent_with_signed_contract_no_repetition(conversation):
    ask, _ = conversation
    assert not ask("我签了租房合同，房东拒不退还押金，怎么办？").waiting_for_slot


def test_tenure_dispute_does_not_prompt_for_deposit(conversation):
    ask, _ = conversation
    question = ask("房屋租赁合同没有约定租期怎么处理？")
    assert [s["key"] for s in question.need_slots] == ["has_lease"]
    assert not ask("A. 有书面租赁合同").waiting_for_slot


def test_identified_administrative_action_asks_only_time(conversation):
    ask, _ = conversation
    question = ask("政府信息公开申请被拒绝怎么办？")
    assert [s["key"] for s in question.need_slots] == ["timeline"]


def test_l2_persists_during_intake_and_resets_on_new_case(conversation):
    ask, model = conversation
    question = "公司拖欠我80万元工资怎么办？"
    assert ask(question).risk_level == "L2"
    assert ask("我签了合同").risk_level == "L2"
    assert ask("我还要准备什么？").force_lawyer_cta
    assert ask("那赔偿金额怎么计算？").risk_level == "L2"
    new = ask("另一个问题，房东不退押金怎么办？")
    assert new.scene == "房屋租赁" and new.risk_level == "L3"
    ask("我签了租赁合同")
    assert question not in str(model.call_args.args)


def test_l1_followup_blocked_until_new_topic(conversation):
    ask, model = conversation
    assert ask("我被刑事拘留了").mode == "risk_block"
    assert ask("那我该怎么办？").mode == "risk_block"
    model.assert_not_called()
    assert ask("劳动合同法第三十九条原文").risk_level == "L3"
    assert model.call_args.args[1] == []


def test_l2_threshold_uses_complete_number(monkeypatch):
    monkeypatch.setattr(chat_service.settings, "risk_l2_amount_yuan", 500000)
    assert classify_risk("欠款10万元").level == "L3"
    assert classify_risk("欠款500000元").level == "L2"
    assert classify_risk("已付定金1万元，剩余80万元未付").level == "L2"


def test_adjacent_article_mixed_numbers():
    hits = [
        {"title": "甲示范法", "article": "第十条"},
        {"title": "中华人民共和国乙示范法", "article": "第十条"},
    ]
    result = verify_answer("《乙示范法》第10条[1][2]", hits)
    assert result.answer == "《乙示范法》第10条[1]"
    assert result.sources == hits[1:]
    assert not result.ok


def test_metadata_omits_diagnostics():
    source = dict(id="1", doc_id="2", title="法", category="法律", text="样本", score=1, internal=True)
    result = rag.RagResult(answer="示例", sources=[source], related_cases=[source], critic_issues=["x"])
    metadata = result.message_metadata()
    assert "critic_issues" not in metadata and "routed_reason" not in metadata
    assert "internal" not in metadata["sources"][0] and "internal" not in metadata["related_cases"][0]


@pytest.mark.parametrize("error", [None, RuntimeError("offline")])
def test_contract_review_does_not_attach_uncited_hits(monkeypatch, error):
    store = Mock()
    store.search.return_value = [{"id": "1", "title": "甲示范法", "text": "示例"}]
    monkeypatch.setattr(contract_review, "get_store", lambda: store)
    monkeypatch.setattr(contract_review, "chat", Mock(return_value="示例", side_effect=error))
    result = contract_review.review_contract(title="示例合同", text="约定内容")
    assert not result["sources"]


def test_lead_push_is_opt_in():
    request = dict(title="租房纠纷", summary="押金未退", scene="房屋租赁", region="示例市", contact="hello")
    assert not LeadCreateRequest(**request).allow_push
    assert LeadCreateRequest(**request, allow_push=True).allow_push


@pytest.mark.parametrize("question", [
    "老板原本跟我说的一个月7200，结果恶意扣除工资，到手3100怎么办",
    "签了劳动合同，月薪7,200，工资只发了3100元，怎么办？",
    "公司说好每月7200，实际到账3100，刚上了一个月",
])
def test_pay_gap_asks_for_only_the_reason_and_preserves_request(conversation, question):
    ask, model = conversation
    first = ask(question)
    assert [s["key"] for s in first.need_slots] == ["pay_reason"]
    assert "4100" in first.answer and "工资条" in first.answer
    model.side_effect = lambda *_: rag._unanswered("slow:unavailable", "暂时无法分析。")
    last = ask("把我工资正常发给我")
    assert "4100" in last.answer and "不能直接" in last.answer and "主要诉求" not in last.answer
    assert not last.waiting_for_slot and not last.sources
    assert "把我工资正常发给我" in model.call_args.args[0] and "7200" in model.call_args.args[0]


@pytest.mark.parametrize(("response", "suggestion"), [
    ("A", "请提供"), ("B", "扣款金额"), ("C", "出勤天数"), ("扣的是迟到罚款", "扣款金额"),
])
def test_pay_deductions_offer_matching_steps(conversation, response, suggestion):
    ask, model = conversation
    model.side_effect = lambda *_: rag._unanswered("slow:unverified", "未核实。", question="入职多久？")
    assert ask("老板扣我工资怎么办？").need_slots[0]["key"] == "pay_reason"
    result = ask(response)
    assert not result.waiting_for_slot and suggestion in result.answer and "入职多久" not in result.answer


def test_pay_gap_uses_known_reason_no_invented_amount(conversation):
    ask, model = conversation
    model.side_effect = lambda *_: rag._unanswered("slow:no_hit", "未核实。")
    result = ask("公司克扣工资，说是迟到罚款，到手2600，怎么办？")
    assert not result.waiting_for_slot and "扣款金额" in result.answer and "相差" not in result.answer
    assert slots.extract_known_slots("劳动用工", "刚上一个月")["hire_date"] == "一个月"
    assert "pay_rate" not in slots.extract_known_slots("劳动用工", "我被拖欠一个月工资，差3000块")


def test_insurance_inquiry_asks_about_records_instead_of_generic_tenure(conversation):
    ask, model = conversation
    first = ask("老板不给我交社保怎么办？")
    assert [s["key"] for s in first.need_slots] == ["insurance_record"]
    assert "缴费记录" in first.answer
    assert not model.called
    model.side_effect = lambda *_: rag._unanswered("slow:unverified", "没有核实到相关依据。")
    final = ask("B. 之前交过，后来有月份断缴")
    assert not final.waiting_for_slot and not final.sources
    assert "老板不给我交社保" in model.call_args.args[0] and "断缴" in model.call_args.args[0]
    assert "逐月对照" in final.answer and "？" not in final.answer


def test_existing_record_or_skip_is_respected(conversation):
    ask, model = conversation
    assert not ask("我查过社保缴费记录，有月份断缴怎么办？").waiting_for_slot
    assert model.called
    assert not ask("新问题，公司不给交社保怎么办？", skip_slots=True).waiting_for_slot
    assert not ask("社会保险法第五十八条的法条原文是什么？").waiting_for_slot


def test_unverified_follow_up_is_concrete_scoped_and_not_repeated(conversation):
    ask, model = conversation
    model.side_effect = lambda *_: rag._unanswered("slow:unverified", "未核实。")
    assert ask("公司拖欠我两个月工资怎么办？").waiting_for_slot
    first = ask("A. 已签订书面劳动合同")
    assert first.answer_sections[-1].kind == "follow_up"
    assert "工资条" in first.answer
    later = ask("暂时没有。")
    assert "公司拖欠我两个月工资" in model.call_args.args[0]
    assert "工资条" not in later.answer
    assert not later.sources
    assert "工资条" not in ask("换个问题，房东不退押金怎么办？").answer


def test_recovery_keeps_existing_question_and_skip(conversation):
    ask, model = conversation
    model.side_effect = lambda *_: rag._unanswered("slow:insufficient", "未核实。", question="何时到期？")
    result = ask("我签了租房合同，房东不退押金怎么办？")
    assert result.answer == "未核实。何时到期？"
    model.side_effect = lambda *_: rag._unanswered("slow:no_hit", "未检索到。")
    assert ask("换个问题，公司拖欠我工资怎么办？", skip_slots=True).answer == "未检索到。"


@pytest.mark.parametrize(("choice", "step"), [
    ("A", "参保地"), ("B", "缺失月份"), ("C", "电子社保卡"),
    ("D. 金额不对", "缴费基数"), ("不知道怎么查？", "电子社保卡"),
])
def test_record_answer_ends_intake_even_if_model_repeats(conversation, choice, step):
    ask, model = conversation
    model.side_effect = lambda *_: rag._unanswered(
        "slow:insufficient", "未核实。", question="实际开始工作的时间和签订书面合同的情况分别是什么？")
    assert ask("老板不给交社保怎么办？").need_slots[0]["key"] == "insurance_record"
    reply = ask(choice)
    assert step in reply.answer and "？" not in reply.answer and not reply.sources
    assert not reply.waiting_for_slot and reply.answer_sections[-1].kind == "materials"


@pytest.mark.parametrize("message", [
    "我和丈夫还没离婚，有未成年子女，想争取抚养权",
    "我有书面合同，签的是买卖合同，对方不交货怎么办？",
    "我继承遗产怎么办？",
])
def test_guide_avoids_known_and_unrelated_questions(conversation, message):
    ask, model = conversation
    assert not ask(message).waiting_for_slot
    model.assert_called_once()


def test_new_employer_does_not_inherit_old_evidence(conversation):
    ask, model = conversation
    ask("我入职三年，月薪8000，签了合同，公司把我辞退了")
    assert ask("另一家公司不给交社保怎么办？").need_slots[0]["key"] == "insurance_record"
    ask("C")
    assert "8000" not in str(model.call_args) and "辞退" not in str(model.call_args)


def test_explicit_skip_provides_a_step_instead_of_another_question(conversation):
    ask, model = conversation
    model.side_effect = lambda *_: rag._unanswered("slow:insufficient", "未核实。", question="什么时候入职？")
    assert ask("老板不给交社保怎么办？").waiting_for_slot
    reply = ask("请根据已有信息直接分析", skip_slots=True)
    assert "？" not in reply.answer and "电子社保卡" in reply.answer
    assert not reply.sources and not reply.waiting_for_slot


@pytest.mark.parametrize(("message", "prompt"), [
    ("我签了租房合同，房东不退押金怎么办？", "扣押金"),
    ("我有书面买卖合同，对方不交货怎么办？", "怎样约定"),
    ("我继承遗产怎么办？", "遗嘱"),
    ("朋友借钱不还，我怎么办？", "还款"),
])
def test_no_hit_clarifies_only_once(conversation, message, prompt):
    ask, model = conversation
    model.side_effect = lambda *_: rag._unanswered("slow:no_hit", "未核实。")
    first = ask(message)
    assert prompt in first.answer and first.answer_sections[-1].kind == "follow_up"
    last = ask("我不清楚。")
    assert "？" not in last.answer and not last.sources
    assert last.answer_sections[-1].kind == "materials"
