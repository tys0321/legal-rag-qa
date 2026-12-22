"""从本话题的用户消息重建追问上下文。会话状态只记位置，不复制原话。"""
from __future__ import annotations

import re

from app.services import slots, wage_gap


CORRECTION = re.compile(r"更正|修正|纠正|说错了|记错了|写错了|刚才.{0,8}有误|不是.{1,24}[，,]?而是")
_FOLLOW_UP = re.compile(
    r"^(?:那|这种情况|这样|这笔|这个|上述|刚才|之前说的|本案|对方又|如果是|要是|"
    r"我?还(?:要|能|需|可以)|补充|接着|继续|还有一点|具体来说|然后呢|怎么办|怎么证明|"
    r"原帖|(?:平台|客服)(?:已经|已|驳回|拒绝|没回|不处理|不理|不管)|(?:我)?(?:已(?:经)?|还没)(?:举报|投诉|复核|截图)|"
    r"接下来|下一步|怎么维权|如何维权|还有哪些材料|需要哪些证据|"
    r"我?(?:该|应该|可以|要)?(?:去)?(?:哪里|哪儿|找谁)(?:投诉|申请|处理|反映|查|咨询)|"
    r"(?:能|可以)(?:退|要回|赔|拿回)(?:钱|款|回来)?吗|这跟.{1,12}有什么关系|"
    r"(?:他们|单位|商家|对方|房东|他|她)(?:说|回复|不肯|拒绝|已经|同意|不同意|不愿|愿意)|"
    r"(?:钱|这笔钱|卡里|转给|流水|银行流水|查了流水|用途|用来|花在|花到|不知道钱|没查到|是我婚前|是工资|有未成年子女|家用|日常消费|家庭开支|日常开销))"
)
_QUESTION = re.compile(r"[？?]|怎么|如何|是否|能否|可不可以|为什么|怎么办|什么|吗[。！!]*$")
_OPTION = re.compile(r"^(?:选(?:项)?\s*)?[A-Da-d](?:[.、．:：\s]+.*)?$")
_SKIP = "请根据已有信息直接分析"


def continues_dispute(message: str) -> bool:
    """证据缺口、当事人反馈和程序进展可能出现在句中，不能只认句首连接词。"""
    from app.services.fact_finding import asks_for_proof, missing_records, reports_record
    return bool(
        asks_for_proof(message) or missing_records(message) or reports_record(message)
        or re.search(r"^(?:她|他|他们|对方|那边|人家|警方|民警|警察|派出所|物业|平台|店家)(?:又|也|还|已经|现在|准备|刚|要|让|叫|说|找|要求|坚持|联系|报警|报案|通知|问|拒绝|否认|不认|不承认|没|没有)", message)
        or re.search(r"^(?:我)?(?:只有|就有|只剩|只找到|找到了|已提供|拿不到|查不到|没人看见|记不清|不在场|当时|那天|那个时候|这个时间|大概是|他当时|她当时)", message)
    )


def is_supplement(message: str) -> bool:
    """补述事实常常没有连接词。独立问题、规则查询和显式切换另行处理。"""
    if slots.is_direct_lookup(message):
        return False
    if CORRECTION.search(message) or _FOLLOW_UP.search(message) or continues_dispute(message):
        return True
    if re.search(r"(?:没|未|拒绝)(?:有)?(?:说|写|明确|告知|解释|说明).{0,4}(?:怎么|如何|什么)", message):
        return True
    if not _QUESTION.search(message):
        return not re.search(r"我想(?:问|咨询)|请(?:问|解释|介绍)|帮我(?:查|写)", message)
    if re.search(r"(?:这|那)(?:些|个|张|份|段|种|次|笔|项|条|件)|有用吗|能用吗|管用吗|可以作为|(?:其他|别的|另外的)(?:办法|方法|渠道|方式|途径|材料|证据)|还(?:能|可以|有)", message):
        return True
    # 短追问经常只有动作和疑问词，缺乏能独立检索的对象。
    return bool(len(message) <= 20 and not slots.detect_scene(message) and re.search(
        r"^(?:我|咱们)?(?:应该|该|先|要|可以|能|去|还能|还|现在|具体|接着|到底|直接|需要|得|找谁|找哪|有别的|有没有其他|怎样|怎么|如何)", message
    ))


def asks_for_detail(mode: str, answer: str) -> bool:
    """只用提问标记判断下一轮是否可能补充事实，不引用助理的表述。"""
    return mode == "slow" and ("**还需核对**" in answer or answer.rstrip().endswith(("？", "?")))


def _prior_indices(turns: list[dict], state: dict, waiting: bool) -> list[int]:
    indices = state.get("_context")
    if isinstance(indices, list):
        return [i for i in indices[:3] if type(i) is int and 0 <= i < len(turns) and turns[i]["role"] == "user"]
    # 旧会话在未完成要素引导时恢复首问，其余只考虑最近一次用户提问。
    users = [i for i, m in enumerate(turns) if m["role"] == "user"]
    return users[:1] if waiting else users[-1:]


def _remove_replaced_facts(scene: str, text: str, changes: dict) -> str:
    """只移除与新值冲突的已识别事实片段，保留其他问题与条件。"""
    if not changes:
        return text
    if scene == "劳动用工":
        text = wage_gap.remove_superseded(text, changes)
    parts = re.split(r"(?<=[，,。；;！!？?\n])", text)
    kept = []
    for part in parts:
        facts = slots.extract_known_slots(scene, part)
        for key, old in facts.items():
            if key not in changes or changes[key] == old:
                continue
            # 保留同一句中用户的诉求，旧数值不再用于检索，也不把新值改写进原话。
            if key in {"monthly_wage", "arrears", "hire_date", "timeline", "product"} and part.count(old) == 1:
                part = part.replace(old, "…")
            else:
                part = ""
                break
        if part:
            kept.append(part)
    return "".join(kept)


def enrich_question(message: str, turns: list[dict], state: dict, scene: str, *,
                    waiting: bool, skip_slots: bool) -> tuple[str, list[int]]:
    """首问和最近两次用户补充供下一轮使用。当前用户输入保持完整，排在末尾。"""
    current = len(turns)
    prior = _prior_indices(turns, state, waiting)
    correction = CORRECTION.search(message)
    continuing = waiting or is_supplement(message) or (
        state.get("_clarifying") and (
            not _QUESTION.search(message)
            or re.match(r"^(?:我)?(?:手里)?(?:有|没|不清楚|不知道|暂时)", message)
        )
    )
    if not prior or not continuing:
        return message, [current]
    if waiting:
        # 槽位值由 slots_context_text 统一附加，不能把选择题字母当成独立事实。
        prior = prior[:1]
    changes = {}
    last_change = None
    # 无法定位字段的更正（例如“记错了，是上周五”）替换紧邻的补充。
    updates = slots.extract_known_slots(scene, message) if correction and scene else {}
    if correction and scene == "劳动用工":
        updates.update(wage_gap.extract(message))
    if correction and not updates and len(prior) > 1:
        prior = prior[:-1]
    for i in prior[1:]:
        previous = turns[i]["content"]
        if CORRECTION.search(previous):
            last_change = i
            changes.update(slots.extract_known_slots(scene, previous))
            if scene == "劳动用工":
                changes.update(wage_gap.extract(previous))
    changes.update(updates)
    context = []
    for i in prior:
        old = turns[i]["content"].strip()
        if old == _SKIP or _OPTION.fullmatch(old):
            continue
        old = _remove_replaced_facts(scene, old, changes)
        if len(old) > 320:
            old = old[:160] + "…" + old[-160:]
        if old:
            context.append(old)
    represented = waiting and re.fullmatch(r"(?:选(?:项)?\s*)?[A-Ca-c]", message.strip())
    if not (context and (represented or (skip_slots and message == _SKIP))):
        context.append(message)
    # 仍保留原问时，最近的更正不能先于原问被挤出窗口。
    recent = [last_change] if last_change is not None else prior[1:][-1:]
    keep = prior[:1] if waiting and (represented or skip_slots or _OPTION.fullmatch(message.strip())) else [prior[0], *recent, current]
    return "\n补充信息：".join(context), keep
