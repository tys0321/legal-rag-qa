"""没有可靠依据时，仅追问仍缺失的一项可核对事实。"""
from __future__ import annotations

import re

from app.schemas.chat import AnswerSectionOut
from app.services import reimbursement, wage_gap
from app.services.evidence_plan import validated_question
from app.services.fact_finding import practical_steps, missing_records, next_action, record_conflict
from app.services.publication_actions import publication_help, publication_steps
from app.services.rag import RagResult, _legacy_answer

# 触发词、已答线索、问题。只检查用户陈述，不把生成的文字当成用户事实。
_DEPOSIT_REASON = r"扣款理由|理由是|因为|损坏|清洁费|违约金|没说原因|(?:说|称).{0,6}(?:脏|划痕|弄坏|维修|清洁)"
_SHOP_RESPONSE = r"拒绝|拒退|不同意|不肯|不给退|不理|没回应|没回复|回复了|答复|同意退款"
_QUESTIONS = (
    (r"社保|社会保险", r"缴费记录|缴费明细|断缴|漏缴|少缴|停缴|查过|查不到|查到|怎么查|保险记录",
     "您查过这家单位的社保缴费记录吗，是一直没有记录，还是有月份断缴？"),
    (r"工资|欠薪", r"工资条|工资单|流水|转账|考勤|打卡|欠条|没有证据",
     "您手里有工资条、银行流水或考勤记录中的哪几种？"),
    (r"老板.{0,6}让我滚", r"明确通知|不用再来|辞退通知",
     "单位有没有明确通知你以后不用再来上班？"),
    (r"辞退|开除|解除劳动|炒鱿鱼|不要我了|不用来了|让我走人|被裁|裁员", r"书面通知|口头通知|微信通知|通知书|辞退信",
     "单位是怎样通知您离开的，当时说的理由是什么？"),
    (r"工伤", r"认定书|已认定|还没申请|申请过",
     "目前是否申请过工伤认定，进展到哪一步了？"),
    (r"押金", _DEPOSIT_REASON,
     "房东说过扣押金的具体原因吗？"),
    (r"交通事故|被撞|被车撞|车祸|追尾", r"认定书|责任认定|全责|次责|主责|同等责任|没定责",
     "交警是否出具了事故认定书，责任划分是怎样的？"),
    (r"退款|退货|假货|商家|网购", _SHOP_RESPONSE,
     "商家收到你的要求后怎么回复的？"),
    (r"借款|借钱|欠钱|欠款|还钱|没还|借的.{0,8}[元块钱]", r"借条|转账|还款日期|到期|聊天记录",
     "当时约定什么时候还款，手上还有借条或转账记录吗？"),
    (r"继承|遗产", r"遗嘱|遗赠",
     "目前有没有发现遗嘱或其他财产处置文件？"),
    (r"赡养", r"生活费|护理|医疗费|照料",
     "目前分歧主要在生活费用、医疗费用还是日常照料？"),
    (r"合同|违约", r"约定了|写明|原文|没约定|没有约定|合同没签|没签.{0,4}合同",
     "双方对有争议的事项是怎样约定的？"),
    (r"离婚|抚养|婚姻", r"达成一致|已协商|协商过|谈不拢|抚养费|抚养权|探望|财产分割|彩礼",
     "双方目前在哪一件事情上还没有达成一致？"),
    (r"行政处罚|行政诉讼|行政复议", r"送达|收到|签收",
     "您是什么时候收到相关决定或通知的？"),
)


_NEXT = {
    "劳动用工": "先把入职、实际工作和争议发生的日期排好，逐项对照合同、工资记录及单位通知，保留有分歧的原始记录。",
    "房屋租赁": "按入住、付款和交接时间整理租约、转账凭证、交接照片及双方沟通，标出双方说法不一致的费用。",
    "婚姻家事": "把双方已达成一致和仍有分歧的事项分开列出，保留原有协议与相关支出凭证。",
    "交通事故": "先保存现场资料和已有的事故处理文书，将维修、医疗和已付费用逐项列明。",
    "消费维权": "把下单时的商品说明、付款记录和售后回复放在一起，对照你要求的处理方式和商家的答复。",
    "行政诉讼": "先保留决定或答复及送达凭证，记录实际收到的日期，尽快核对文书里的救济途径及期限。",
    "合同纠纷": "对照合同原文，分别列出到期日、已经履行的部分和仍有争议的部分，把付款或交货记录对应到每一项。",
}
_GENERAL = "先按时间列出双方做过什么、在哪里出现分歧，保留相关原件。涉及期限或已有正式文书时，请尽快请专业人士核对。"


def insurance_step(record: str) -> str:
    if re.search(r"没查过|还没查(?!到)|未查询|哪里查|怎么查|不清楚|不知道", record):
        return ("先在电子社保卡或国家社会保险公共服务平台查看个人社保权益记录，选择参保地、年份，"
                "逐月对照养老保险缴费单位和月份。医保记录可向参保地医保部门核对。")
    if re.search(r"断缴|断交|停缴|停交|漏缴", record):
        start = "先列出最后正常缴费的月份和缺失月份，向单位核对申报、补缴情况。"
    elif re.search(r"少缴|少交|基数|金额|险种", record):
        start = "按月份和险种列出有疑问的缴费基数及金额，向当地经办机构核对计算口径。"
    else:
        start = "先确认查询的参保地、单位全称和月份是否正确，再向单位核对参保登记和缴费凭证。"
    return start + "逐月对照入职记录与工资条上的扣款，仍有出入时可向当地社保经办机构核实登记和受理渠道。"


def _known(prompt: str, facts: dict, topic: list[dict], text: str) -> bool:
    if any(m["role"] == "assistant" and prompt in m["content"] for m in topic):
        return True
    if re.search(_DEPOSIT_REASON, text) and re.search(r"扣款理由|扣押金的.*原因", prompt):
        return True
    if re.search(_SHOP_RESPONSE, text) and re.search(r"商家.*回复", prompt):
        return True
    return any(facts.get(key) and re.search(pattern, prompt) for key, pattern in (
        ("has_contract", r"是否签|签订书面|签过.*合同|有无.*合同"),
        ("hire_date", r"入职多久|何时入职|实际开始工作"),
        ("insurance_record", r"缴费记录|社保.*断缴"),
        ("timeline", r"何时收到|什么日期.*收到|多久了"),
        ("proof", r"是否保留|有.*凭证吗"),
        ("liability", r"责任认定|责任划分|事故认定书"),
        ("injury", r"是否有人受伤|谁受伤"),
        ("children", r"是否有.*子女|有没有.*孩子"),
        ("has_lease", r"是否签.*租|有.*租赁合同吗"),
        ("demand", r"提出了什么要求|希望.*处理|主要诉求|诉求是什么"),
        ("claim", r"主要诉求|诉求是什么|希望单位先做什么"),
        ("issue", r"主要争议|哪一件事情上还没有达成一致"),
        ("dispute", r"争议焦点"),
        ("evidence", r"证据准备情况"),
        ("product", r"消费金额|花了多少钱"),
    ))


def _add_step(result: RagResult, step: str) -> None:
    result.answer_sections = [s for s in result.answer_sections if s.kind != "follow_up"]
    result.answer_sections.append(AnswerSectionOut(kind="materials", title="可以先做的事", text=step))
    result.answer = _legacy_answer(result.answer_sections)


def clarify_unanswered(result: RagResult, question: str, facts: dict, topic: list[dict],
                       scene: str = "", *, allow_question: bool = True) -> None:
    """一个事实缺口只问一次。缺少依据时不把找法条的任务推给当事人。"""
    if result.mode != "slow" or not result.answer_sections:
        return
    text = question.split("\n\n【案情要素】", 1)[0]
    latest = text.rsplit("\n补充信息：", 1)[-1]
    continuing = "\n补充信息：" in text
    # 缺失记录独立于模型是否选出条文、是否生成核对建议，也不受检索窗口截断影响。
    absent = missing_records(latest, set(facts.get("_absent", []))) if continuing else missing_records(text)
    facts["_absent"] = sorted(absent)
    previous = next((m["content"] for m in reversed(topic) if m["role"] == "assistant"), "") if continuing else ""
    if publication_help(text):
        step, prompt = publication_steps(text, absent)
        facts["_proof"] = {"task": "发布", "absent": sorted(absent)}
        result.answer_sections = [s for s in result.answer_sections if s.kind not in {"materials", "follow_up"}]
        _add_step(result, step)
        if prompt and allow_question and validated_question(prompt) and not _known(prompt, facts, topic, text):
            result.answer_sections.append(AnswerSectionOut(kind="follow_up", text=prompt))
            result.answer = _legacy_answer(result.answer_sections)
        return
    if reimbursement.applies(text):
        step, prompt = reimbursement.advice(text, absent, previous)
        if not result.sources:
            result.answer_sections = [AnswerSectionOut(
                kind="notice", text="还需核对单位报销制度和审批情况，不能仅凭‘一直拖着’判断单位是否违法。",
            )]
        _add_step(result, step)
        if prompt and allow_question and not _known(prompt, facts, topic, text):
            result.answer_sections.append(AnswerSectionOut(kind="follow_up", text=prompt))
            result.answer = _legacy_answer(result.answer_sections)
        return
    _clarify(result, text, facts, topic, scene, allow_question)
    sections = result.answer_sections
    materials = [s for s in sections if s.kind == "materials"]
    # 仅替换重复或自相矛盾的整理建议。法条、效力提示和引用编号不参与改写。
    conflicts = any(record_conflict(item, absent) for s in materials for item in s.items or [])
    prompts = [s for s in sections if s.kind == "follow_up"]
    guidance = [s for s in sections if s.kind in {"guide", "analysis", "materials"}]
    stalled = previous and not prompts and guidance and all(s.text in previous for s in guidance)
    if conflicts or stalled:
        action = next_action(text, (facts.get("_proof") or {}).get("task", ""), previous)
        if not conflicts and facts.get("claim") == wage_gap.CLAIM:
            action = wage_gap.step(facts) + "\n\n" + action
        result.answer_sections = [s for s in sections if s.kind != "materials"]
        result.answer_sections.append(AnswerSectionOut(kind="materials", title="可以先做的事", text=action))
        result.answer = _legacy_answer(result.answer_sections)


def _clarify(result: RagResult, text: str, facts: dict, topic: list[dict],
             scene: str, allow_question: bool) -> None:
    follow = next((s for s in result.answer_sections if s.kind == "follow_up"), None)
    latest = text.rsplit("\n补充信息：", 1)[-1]
    plan = None if scene in {"房屋租赁", "消费维权"} and "投诉" in latest else practical_steps(
        text, result.fact_task, bool(result.sources), facts
    )
    if plan:
        step, prompt = plan
        # 核实事实不需要猜测法律结论。保留已验证的条文和效力提示，移除与缺失记录冲突的旧清单。
        result.answer_sections = [s for s in result.answer_sections if s.kind not in {"materials", "follow_up"}]
        if not result.sources and all(s.kind == "notice" for s in result.answer_sections):
            result.answer_sections = [AnswerSectionOut(
                kind="notice", text="以上是核对事实的方法，不能单凭这些线索判定责任。",
            )]
        _add_step(result, step)
        if prompt and allow_question and validated_question(prompt) and not _known(prompt, facts, topic, text):
            result.answer_sections.append(AnswerSectionOut(kind="follow_up", text=prompt))
            result.answer = _legacy_answer(result.answer_sections)
        return
    if scene == "婚姻家事" and "离婚" in text and facts.get("married") == "未登记":
        _add_step(result, "你提到没有领证。先区分从未办理结婚登记和已登记但证件遗失，核实登记记录。若从未登记，请说明现在主要要处理共同出资、孩子抚养，还是结束同居。")
        return
    if scene == "婚姻家事" and "离婚" in text and "抚养费" not in text and re.search(
        r"银行卡|存款|积蓄|余额|卡里|卡上|钱.{0,10}(?:花|用|转|取)|转走|挥霍|转移.{0,4}财产", text
    ):
        step = ("先在银行查询并保存自己账户的完整流水，标出异常交易的时间、金额和收款方。"
                "把资金来源和去向分开核对，区分家庭开支、取现和转给他人的款项。"
                "如果账户仍有未经允许的交易，立即联系银行核查并保护账户。"
                "仅凭卡在你名下、你事先不知情或余额减少，还不能确定钱的归属和用途。")
        if re.search(r"转给|转到|转走|转出|取现|流水显示", text):
            step = ("把有争议的交易逐笔列出来，保留银行流水和电子回单，标明收款方、用途以及你什么时候发现的。"
                    "再用入账记录区分婚前积蓄、婚后收入和其他来源。仅凭转账记录不能认定对方恶意转移财产，也无法承诺追回。")
        elif re.search(r"家用|日常消费|家庭开支|日常开销", latest):
            step = "把能与房租、生活费、孩子支出等对应的家庭开销和用途未明的支出分开，先核对有争议的几笔。不能只因事前不知情就认定为挥霍。"
        if re.search(r"有未成年子女|孩子|女儿|儿子", str(facts.get("children", ""))) and not re.search(
            r"没有|无未成年|已成年", facts["children"]
        ):
            step += "孩子方面，先列出日常由谁照顾、今后跟谁生活、生活教育费和探望怎么安排。"
        _add_step(result, step)
        if allow_question and not facts.get("_clarifying"):
            prompt = "你查过流水吗，能看出这笔钱是日常消费、取现，还是转给了别人？"
            if re.search(r"转给|转到|取现|日常消费|家庭开支|没查|查不到|不知道去向|不清楚|流水显示", text):
                prompt = "对方是否同意离婚，还是双方已经谈不拢？"
            if not _known(prompt, facts, topic, text) and not (
                "同意离婚" in prompt and re.search(r"同意|不愿|不肯|拒绝|谈不拢", text)
            ):
                result.answer_sections.append(AnswerSectionOut(kind="follow_up", text=prompt))
                result.answer = _legacy_answer(result.answer_sections)
        return
    if scene == "婚姻家事" and facts.get("issue") == "离婚" and not result.sources and not follow:
        _add_step(result, "先核对结婚登记情况，列出子女照顾安排、财产和债务中尚未谈妥的部分。双方如有分歧，保留沟通和相关凭证。")
        if (allow_question and not facts.get("_clarifying") and not re.search(r"不同意|不愿意|同意离婚|谈不拢", text)
                and not any("对方现在是否同意离婚" in t["content"] for t in topic if t["role"] == "assistant")):
            result.answer_sections.append(AnswerSectionOut(kind="follow_up", text="对方现在是否同意离婚？"))
            result.answer = _legacy_answer(result.answer_sections)
        return
    if scene == "劳动用工" and facts.get("claim") == wage_gap.CLAIM:
        _add_step(result, wage_gap.step(facts))
        return
    record = facts.get("insurance_record") if facts.get("claim") == "社保缴费" else None
    if record:
        _add_step(result, insurance_step(record))
        return
    if result.routed_reason.startswith(("slow:verified_guide", "slow:unverified", "slow:insufficient", "slow:no_hit", "slow:unavailable")):
        if scene == "房屋租赁" and "投诉" in latest:
            _add_step(result, "先整理租约、付款记录、退房交接照片和房东的扣款说明。可向房屋所在地政务服务热线询问当地租赁纠纷受理或调解渠道。")
            return
        if scene == "消费维权" and re.search(r"投诉|能退|可以退", latest):
            _add_step(result, "保留下单时的商品说明、付款记录、退款申请和商家的扣款或拒绝理由。线上订单可在原订单的售后入口查看申诉渠道和处理进度。")
            return
    if follow:
        if allow_question and not facts.get("_clarifying") and not _known(follow.text, facts, topic, text):
            return
        result.answer_sections = [s for s in result.answer_sections if s.kind != "follow_up"]
        result.answer = _legacy_answer(result.answer_sections)
    if (result.sources or result.routed_reason not in {"slow:unverified", "slow:insufficient", "slow:no_hit", "slow:unavailable"}
            or any(part.kind != "notice" for part in result.answer_sections)):
        return
    social = facts.get("claim") == "社保缴费" or (
        re.search(r"社保|社会保险", text) and not re.search(r"工伤|社保卡|灵活就业|居民社保|城乡居民", text)
    )
    # 一轮额外追问后直接给核对步骤，避免连续索要同一类材料。
    if allow_question and not facts.get("_clarifying"):
        for trigger, known, prompt in _QUESTIONS:
            if trigger == r"合同|违约" and scene and scene != "合同纠纷":
                continue
            if not re.search(trigger, text):
                continue
            if (re.search(known, text) or not validated_question(prompt) or _known(prompt, facts, topic, text)):
                break
            result.answer_sections.append(AnswerSectionOut(kind="follow_up", text=prompt))
            result.answer += "\n\n" + prompt
            return
        else:
            if not scene:
                _add_step(result, next_action(text, result.fact_task, ""))
                prompt = "你希望对方接下来怎么处理这件事？"
                if re.search(r"拒绝|不认|不肯|不同意|不理|不回|要求|希望|想要|不让|不愿", text):
                    return
                if not _known(prompt, facts, topic, text):
                    result.answer_sections.append(AnswerSectionOut(kind="follow_up", text=prompt))
                    result.answer += "\n\n" + prompt
                    return
    if social:
        step = insurance_step("还没查过")
    elif facts.get("claim") == "未签劳动合同":
        step = "先保存入职通知、考勤和工资流水，按实际开始工作和提出签约的时间排列，保留单位答复。"
    elif re.search(r"借款|借钱|欠钱|还钱", text):
        step = "请把实际交付金额、约定还款时间和已还款项列成清单，对照借条、转账及催款记录。"
    else:
        step = _NEXT.get(scene, _GENERAL)
    _add_step(result, step)
