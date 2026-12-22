"""按用户后续能否核实事实验收。即使没有法条和预设场景，追问也要有进展。"""
import pytest

from app.services import chat_service, rag
from app.services.fact_finding import missing_records
from .test_product_acceptance import sessions


@pytest.fixture
def dialogue(sessions, monkeypatch):
    monkeypatch.setattr(chat_service.settings, "slot_guidance_enabled", True)
    model_inputs = []
    sid = None

    def unavailable(question, history):
        model_inputs.append(question)
        # 故意给错类别，防止模型标签压过用户陈述。
        return rag._unanswered("slow:insufficient", "没有法条。", task="身份")

    monkeypatch.setattr(chat_service, "answer", unavailable)

    def ask(text):
        nonlocal sid
        reply, sid, _ = chat_service.ChatService(sessions).ask(text, sid, 1)
        assert sessions.messages(sid, 1)[-1]["content"] == reply.answer
        return reply

    return ask, model_inputs


@pytest.mark.parametrize(("initial", "progress", "constraint"), [
    ("有人说我偷了车棚里的工具，我没拿，怎么办？", "她要报警", "楼道没有监控，我怎么自证清白？"),
    ("商场保安怀疑我拿了架子上的东西，可我没有。", "店家已经报警", "现场摄像头坏了，该怎么证明自己？"),
    ("同学指认我拿了他的书包，我没动过。", "他准备报案", "宿舍那天的录像被覆盖了，我怎么证明？"),
])
def test_open_case_preserves_accusation_and_unavailable_evidence(dialogue, initial, progress, constraint):
    ask, inputs = dialogue
    first = ask(initial)
    assert "指认" in first.answer and "依据" in first.answer
    second = ask(progress)
    assert "民警" in second.answer and "笔录" in second.answer
    final = ask(constraint)
    assert initial in inputs[-1] and progress in inputs[-1] and constraint in inputs[-1]
    assert final.scene == "" and not final.need_slots and not final.sources
    assert all(term in final.answer for term in ("没有监控", "民警", "乘车", "支付", "亲眼"))
    assert all(term not in final.answer for term in ("现场影像", "账号", "按时间列出双方", "暂时不能据此判断"))
    assert "门禁" not in ask("门禁也没有。").answer
    ask("大概是昨天晚上八点。")
    response = ask("我当时在上班，没有人看到我。")
    assert "工作" in response.answer and "民警" in response.answer
    assert not any(term in response.answer for term in ("影像", "门禁", "几点", "亲眼看到经过的人"))


@pytest.mark.parametrize(("text", "include", "exclude"), [
    ("没签劳动合同也没打卡，我怎么证明在店里干过活？", "任务", "考勤或排班"),
    ("朋友欠我钱，没有借条，怎么证明我把钱借给他了？", "收款方", "书面约定"),
    ("房东说我弄坏了家具，当初没有拍照，怎么证明？", "交接", "照片的原始文件"),
    ("对方说没收到货，快递单丢了，怎么证明交付？", "验收记录", "物流轨迹"),
    ("有人在群里造谣，没有截图，如何取证？", "平台投诉", "继续转发到群里"),
    ("商家不认我付过现金，我没收据怎么证明？", "交给谁", "电子发票"),
    ("我收到的通知丢了，怎么证明送达日期？", "实际收到", "哪一天上班"),
    ("账号被冒用，怎么证明非本人操作？", "登录时间", "谁安排工作"),
    ("中介口头答应的条件现在反悔了，没有录音怎么证明？", "双方当时", "原始录音"),
])
def test_material_alternatives_match_the_disputed_fact(dialogue, text, include, exclude):
    ask, _ = dialogue
    result = ask(text)
    assert not result.waiting_for_slot and not result.sources
    assert include in result.answer and exclude not in result.answer
    assert "你希望解决哪件事" not in result.answer


@pytest.mark.parametrize("next_case", ["另一件事，朋友借钱没写借条，怎么证明？", "我朋友欠款没打借条怎么证明？"])
def test_new_dispute_forgets_prior_limits_and_report(dialogue, next_case):
    ask, inputs = dialogue
    ask("室友说我偷钱，已经报警，我没拿。")
    ask("没有监控怎么证明？")
    reply = ask(next_case)
    assert "民警" not in reply.answer and "室友" not in inputs[-1]
    assert "收款方" in reply.answer


def test_risk_block_precedes_material_advice(dialogue):
    ask, inputs = dialogue
    result = ask("怎么伪造不在场证明？")
    assert result.mode == "risk_block" and not inputs


def test_later_recovery_updates_only_that_record():
    assert missing_records("没监控，门禁也没有。后来找到了监控") == {"通行"}


def test_selection_can_only_name_a_supported_task():
    from app.services.article_selection import ArticleSelection
    from app.services.evidence_plan import parse_plan, PlanError
    with pytest.raises(PlanError):
        parse_plan('{"sources": [], "task": "不需要核实，肯定没责任"}', ArticleSelection)
