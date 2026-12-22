"""用虚构对话检验整轮输出，不用 HTTP 状态、引用数量或非空字符串代替可用性。"""
import re

import pytest

from app.schemas.chat import AnswerSectionOut
from app.services import chat_service, rag, slots
from app.services.reading_guides import guide_targets
from .test_product_acceptance import consultation, hits, sessions


@pytest.mark.parametrize(("first", "reply", "needed", "wrong"), [
    ("小区车位管理费又涨了，物业不肯给明细，我怎么处理？", "群里发的，没说怎么计算",
     "单价|算式", "租赁|房东"),
    ("我把手表交给修理店，拿回来多了划痕，店主否认怎么办？", "只有工单，没拍照片",
     "工单", "照片的原始文件"),
    ("报了培训班一直不开课，我交的学费怎么退？", "刷卡付的，发票丢了",
     "银行|账单", "电子发票|物流"),
    ("我有租房合同，房东不退押金怎么办？", "说卫生不好，交接时没拍照",
     "退房|扣费", "照片的原始文件|交接照片"),
    ("前夫离婚后没付抚养费，判决已经写了，我怎么要？", "账户只收到一笔转账",
     "抚养费", "恶意转移|婚前积蓄"),
    ("网购的花瓶碎了，我想换货，商家不同意怎么办？", "没拍视频，包装还在",
     "外箱|包装", "现场影像|消费金额"),
    ("我签了采购合同，预付了货款，对方不交货，能退钱吗？", "双方没约定日期",
     "交付时间", "充值|会员|消费余额"),
    ("我骑车被撞了，还没定责，手腕受伤了，怎么办？", "收据没了，医院缴费能查到",
     "收费窗口|缴费明细", "人员伤亡情况"),
    ("我对行政处罚不服，昨天签收，怎么复议？", "文书找不到了，还有办法吗？",
     "副本|文号", "保留决定"),
    ("有人把我照片发到网上不肯删除怎么办？", "原帖已删，同事收到了转发",
     "转发来源", "登录时间|原始页面"),
    ("我把相机借给朋友了，对方不归还该怎么办？", "只口头说过，没有聊天记录",
     "借用|物品", "收款方|还款日|消息记录"),
    ("我把钱借给朋友了，没写借条怎么证明？", "现金交给他，收据也没留",
     "取现|现金", "归还物品|电子发票"),
    ("我把猫送去寄养，接回来受伤了，店里不承认怎么办？", "没拍照片，只有诊断书",
     "诊断|诊疗", "照片的原始文件"),
    ("两车剐蹭，他说我变道了，我没变，如何证明？", "行车记录仪坏了，有目击者",
     "目击者", "维修|现场影像|门禁"),
    ("我同学说是我弄丢了他的东西，怎么澄清？", "当时在外地，门禁也没有",
     "出行|乘车", "门禁"),
    ("办次卡的店换了老板，不认我的余额怎么办？", "当时扫码付的，纸质凭证没留",
     "账单", "收据或电子发票"),
    ("我前几天出差，老板说报差旅费。回来却一直在拖", "一直没给具体原因",
     "报销单是否收到", "欠薪|一定违法"),
    ("出差报销一直没动静", "还没交单", "提交期限", "催办时间"),
    ("出差回来不给报销怎么办", "发票丢了", "补开", "保存出差任务"),
    ("差旅费一直在拖", "已经审批通过了", "付款批次", "交给财务了吗"),
    ("我有买卖合同，对方不肯付款，我有收货单，怎么办？", "签收人说忘了，这张单子有用吗？",
     "签收人|入库", "平台投诉"),
])
def test_unsupported_dialogues_still_advance(consultation, first, reply, needed, wrong):
    service, answer = consultation
    answer.side_effect = lambda *_: rag._unanswered("slow:unavailable", "暂时无法核实。")
    initial, sid, _ = service.ask(first, None, 1)
    assert not initial.waiting_for_slot, initial.answer
    final, _, _ = chat_service.ChatService(service.sessions).ask(reply, sid, 1)
    assert not final.waiting_for_slot and not final.sources
    assert first in answer.call_args.args[0] and reply in answer.call_args.args[0]
    assert final.answer != initial.answer
    assert re.search(needed, final.answer) and not re.search(wrong, final.answer)
    assert service.messages(sid, 1)[-1]["content"] == final.answer


def test_stale_guide_cannot_restore_missing_records_or_discard_citations(consultation, hits):
    service, answer = consultation

    def fixed(*_):
        return rag.RagResult(
            mode="slow", answer="核对交接[1]。", sources=hits[:1], routed_reason="slow:verified_guide",
            answer_sections=[AnswerSectionOut(kind="guide", text="核对交接[1]。", source_refs=[1]),
                             AnswerSectionOut(kind="materials", text="可先整理照片。", items=["照片"]),
                             AnswerSectionOut(kind="validity", text="请核对版本。")],
        )
    answer.side_effect = fixed
    _, sid, _ = service.ask("我有租房合同，房东扣了押金怎么办？", None, 1)
    for msg in ["没有照片，交接单也丢了", "对方不答复", "已经三天了", "昨天又联系过", "还有别的办法吗？"]:
        final, _, _ = service.ask(msg, sid, 1)
        assert final.sources == hits[:1] and "[1]" in final.answer and "请核对版本" in final.answer
        assert "整理照片" not in final.answer
    assert "照片" in slots.get_session_slots(sid)["slots"]["_absent"]
    service.ask("后来找到了照片", sid, 1)
    assert "照片" not in slots.get_session_slots(sid)["slots"]["_absent"]
    service.ask("另一件事，朋友借钱不还该怎么办？", sid, 1)
    assert "交接" not in slots.get_session_slots(sid)["slots"].get("_absent", [])


def test_unverified_travel_reimbursement_still_gets_practical_advice(consultation):
    service, answer = consultation
    answer.side_effect = lambda *_: rag._unanswered("slow:unavailable", "暂时无法核实。")
    result, _, _ = service.ask("我前几天出差，老板说报差旅费。回来却一直在拖", None, 1)
    assert "报销卡在哪一步" in result.answer
    assert "审批记录" in result.answer and "票据" in result.answer
    assert "不能仅凭‘一直拖着’判断" in result.answer
    assert "欠薪" not in result.answer


@pytest.mark.parametrize("message", [
    "出差回来报销一直没动静，我该怎么办？",
    "公司让我出差垫的钱拖着不给报，没人告诉我原因",
    "差旅报销交上去好久了还没下来",
])
def test_travel_reimbursement_paraphrases_get_guidance(consultation, message):
    service, answer = consultation
    answer.side_effect = lambda *_: rag._unanswered("slow:no_hit", "没有找到直接相关依据。")
    result, _, _ = service.ask(message, None, 1)
    assert "出差任务或审批记录" in result.answer
    assert "报销卡在哪一步" in result.answer
    assert "预计何时处理" in result.answer


def test_guide_selection_distinguishes_object_and_state():
    assert not any("消费者" in name for name, _ in guide_targets("采购合同预付了货款，卖家不交货，我要退钱"))
    assert not slots.extract_known_slots("婚姻家事", "她不同意离婚了").get("married")
    assert guide_targets("我想离婚，财产没谈好\n补充信息：对方不同意离婚了")
    assert not slots.extract_known_slots("交通事故", "不确定是否有人受伤").get("injury")
    assert not slots.detect_scene("小区物业费该怎么核算？")


def test_cross_word_overlap_does_not_qualify_as_legal_support():
    from app.services.article_selection import _check_relevance
    from app.services.evidence_plan import PlanError
    unrelated = {"title": "中华人民共和国劳动法", "article": "第三十六条",
                 "text": "第三十六条 国家实行劳动者每日工作时间不超过八小时、平均每周工作时间不超过四十四小时的工时制度。"}
    with pytest.raises(PlanError):
        _check_relevance("维修店把镜头划坏了怎么办？\n补充信息：只有送修时的工单", [unrelated])


def test_implicit_followups_remain_scoped_even_without_a_question_prompt(consultation):
    service, answer = consultation
    answer.side_effect = lambda *_: rag._unanswered("slow:unavailable", "暂时无法核实。")
    first = "有人指认我拿走了快递，我没有，怎么澄清？"
    _, sid, _ = service.ask(first, None, 1)
    service.ask("录像早被覆盖了", sid, 1)
    result, _, _ = service.ask("有没有别的办法？", sid, 1)
    assert first in answer.call_args.args[0] and "时段" in result.answer
    assert "现场影像" not in result.answer
    service.ask("换个问题，我被追尾了，手骨折了，没有定责，怎么办？", sid, 1)
    result, _, _ = service.ask("缴费单找不到了，医院还能查记录吗？", sid, 1)
    assert first not in answer.call_args.args[0] and "医院收费窗口" in result.answer
