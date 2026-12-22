"""个人案件。只在本地整理用户确认过的输入，不调用模型、不推演法律结果。"""
from __future__ import annotations

import re
import threading
from decimal import Decimal

from pydantic import ValidationError

from app.core.errors import AppError
from app.repositories import matters as repo
from app.repositories.sessions import get_session_store
from app.schemas.matter import ChecklistItem, MatterCreate, MatterPreview, PersonalMatterMeta, PersonalTask
from app.services import slots, wage_gap
from app.services.consultation_context import CORRECTION


# 单实例部署中让「检查重复 + 写入」原子化，不改变专业案件的数据结构。
_create_lock = threading.Lock()

# 清单是准备建议，用户自行勾选。禁止由提及某种材料推断为已备齐。
_CHECKLISTS = {
    wage_gap.CLAIM: (
        ("约定工资的合同或谈薪记录", "考勤和计薪明细", "扣款说明与到账流水"),
        ("逐项核对计薪周期、出勤和应发金额", "向单位核对扣款依据及实际到账金额"),
    ),
    "社保缴费": (
        ("劳动合同或其他入职记录", "社保缴费明细和工资条", "单位关于参保、扣款或补缴的回复"),
        ("逐月对照入职时间、缴费单位与代扣记录", "核实有疑问的月份及单位申报情况"),
    ),
    "劳动用工": (
        ("劳动合同或其他用工记录", "工资单或银行流水", "考勤、通知和沟通记录"),
        ("整理入职及争议发生的时间线", "核对工资、已付金额及相关约定"),
    ),
    "房屋租赁": (
        ("租赁合同或租住约定", "租金和押金支付凭证", "房屋交接记录、照片与沟通记录"),
        ("整理租期、交接和沟通时间线", "核对租赁约定及费用明细"),
    ),
    "婚姻家事": (
        ("相关关系证明", "家庭支出与财产记录", "与争议有关的约定和沟通记录"),
        ("列出需要协商的事项", "核对相关约定及履行情况"),
    ),
    "交通事故": (
        ("事故处理记录", "现场照片或视频", "医疗、维修等费用凭证与保险资料"),
        ("按时间整理事故经过", "逐项核对支出及已支付金额"),
    ),
    "消费维权": (
        ("订单与付款凭证", "商品描述、照片与售后记录", "商家或平台的沟通记录"),
        ("整理购买和售后时间线", "确认希望商家如何处理"),
    ),
    "行政诉讼": (
        ("相关申请或决定文书", "送达及签收凭证", "沟通和办理记录"),
        ("核对作出决定的单位", "整理申请、获知及签收时间"),
    ),
    "合同纠纷": (
        ("合同及补充约定", "付款或履行凭证", "双方沟通记录"),
        ("对照合同列出双方约定", "整理实际履行与分歧"),
    ),
    "其他咨询": (
        ("相关协议或通知", "沟通记录与其他凭证"),
        ("整理事件时间线", "确认希望解决的问题"),
    ),
}

_SKIP = re.compile(r"^(?:请根据已有信息直接分析|跳过引导|跳过|直接分析)[。！!]*$")
_GREETING = re.compile(
    r"(?:(?:好的|谢谢[你您]?|感谢[你您]?|多谢|明白了|知道了|辛苦了|再见|拜拜|你好|您好|"
    r"嗨|哈喽|在吗|早上好|下午好|晚上好|大家好|hi|hello|ok)[\s，,。.!！?？~～]*)+",
    re.I,
)
_CHOICE = re.compile(r"^(?:选(?:项)?\s*)?([A-Da-d])(?:[.、．:：\s]+\s*(.*))?$", re.S)
_WAGE = re.compile(
    rf"{wage_gap.MONTHLY_LABEL}"
    r"(?:是|为|[:：])?(?:人民币)?"
    r"([0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?)([万千]?)元?"
)
_REQUEST = re.compile(
    r"^(?:我|本人|我的|本人的)?(?:就是|只)?(?:诉求|希望|要求|请求|主张|打算|想要?|需要|要(?=赔偿|退货|退款|换货|退钱|补偿|拿回))"
    r"(?!知道|咨询|问|了解|确认一下)"
)
_FILLER = re.compile(
    r"^(?:(?:那|请问|现在|接下来|我|该|应该)*"
    r"(?:怎么办|怎么做|如何处理|怎么处理|如何维权|怎么维权)|请问|你好|您好|谢谢|好的|明白了|帮我分析一下)$"
)


def _monthly_wage(text: str) -> str:
    """只接受明确且无歧义的元金额。多笔不同月薪留给本人确认。"""
    values = set()
    for line in text.splitlines():
        line = re.sub(r"\s", "", line)
        if CORRECTION.search(line) and re.search(wage_gap.MONTHLY_LABEL, line):
            values.clear()
        for match in _WAGE.finditer(line):
            tail = line[match.end():]
            prefix = re.split(r"[，。；,;]", line[:match.start()])[-1]
            if re.search(r"假如|如果|假设|比如|对方|员工|同事|朋友|期望|预[期计]|大概|约(?!定)|不足|超过|不到", prefix):
                return ""
            if tail and (tail[0] not in "，。；、,;.!！?？" or re.match(r"[.,，]\d", tail)):
                return ""
            amount = Decimal(match[1].replace(",", ""))
            if amount <= 0 or len(amount.as_tuple().digits) > 20:
                return ""
            values.add(amount * {"万": 10000, "千": 1000, "": 1}[match[2]])
    if len(values) != 1:
        return ""
    return format(values.pop().normalize(), "f")


def _summarize(turns: list[str], scene: str) -> tuple[str, str]:
    """按原句整理，不把泛泛的问句或助手建议变成用户的诉求。"""
    if scene == "劳动用工":
        # 只处理有明确新金额的更正。原始聊天记录保留，预览不混用两版金额。
        turns = turns.copy()
        changes = {}
        for i in range(len(turns) - 1, -1, -1):
            text = turns[i]
            turns[i] = wage_gap.remove_superseded(text, changes, marker="（金额已更正）")
            if CORRECTION.search(text):
                changes = {**wage_gap.extract(text), **changes}
    options = {
        option for slot in (slots.get_scene(scene) or {}).get("slots", [])
        if slot["key"] in {"claim", "demand", "goal", "dispute", "issue"}
        for option in slot.get("options", [])
    }
    if scene == "劳动用工":
        # 旧版会话保存了这些选项原文，恢复时不能按新版选项重新解释。
        options.update({"拖欠工资 / 加班费", "违法解除 / 辞退", "工伤或社保问题"})
    facts, claims = [], []
    for turn in turns:
        for part in re.split(r"[，。；;！!？?\n]+|(?<!\d),|,(?!\d)", turn):
            part = part.strip()
            if not part or _FILLER.fullmatch(part):
                continue
            wage_request = scene == "劳动用工" and wage_gap.extract(part).get("pay_request")
            target = claims if part in options or _REQUEST.match(part) or wage_request else facts
            target.append(part)
    summary = "\n".join(dict.fromkeys(facts))
    requests = "\n".join(dict.fromkeys(claims))
    if len(summary) > 5000:
        summary = summary[:2499] + "\n…\n" + summary[-2498:]
    return summary, requests[:2000]


def _title(scene: str, text: str) -> str:
    """标题只使用场景和简短主题，不截取姓名、号码等原文。"""
    if scene == "劳动用工":
        claim = slots.extract_known_slots(scene, text).get("claim")
        subject = {
            wage_gap.CLAIM: wage_gap.CLAIM,
            "解除劳动关系或辞退": "劳动关系解除",
            "需确认单位是否要求离职": "离职通知核实",
            "未签劳动合同": "未签劳动合同",
        }.get(claim)
        if subject:
            return f"{scene} · {subject}"
    topics = {
        "劳动用工": (
            (r"社保缴费|缴费记录|社会保险费|(?:交|缴|买|上)社保", "社保缴费"),
            (r"工伤", "工伤认定"),
            (r"欠薪|拖欠|工资.{0,6}(未发|没发|没给)|不发工资", "工资拖欠"),
            (r"辞退|开除|解除劳动", "劳动关系解除"),
            (r"加班", "加班费"),
            (r"劳动合同", "劳动合同"),
            (r"工资|月薪", "工资争议"),
        ),
        "房屋租赁": ((r"押金", "押金退还"), (r"租金|房租", "租金争议"), (r"租期|续租", "租期约定")),
        "婚姻家事": ((r"抚养", "子女抚养"), (r"探望", "子女探望"),
                 (r"财产分割|分割(?:夫妻)?(?:共同)?财产", "财产分割"), (r"离婚", "离婚事宜")),
        "消费维权": ((r"退货|退款|退钱|把钱退回来", "退货退款"), (r"假货", "商品真伪")),
        "行政诉讼": ((r"信息公开", "信息公开"), (r"处罚", "行政处罚")),
        "合同纠纷": ((r"违约", "违约争议"), (r"定金", "定金争议")),
    }
    for pattern, subject in topics.get(scene, ()):
        if re.search(pattern, text):
            return f"{scene} · {subject}"
    return f"{scene} · 咨询记录"


def _user_turns(messages: list[dict]) -> list[str]:
    """保留用户原话，选项仅在有明确选择时还原，不收录助手正文或内部字段。"""
    turns = []
    for i, message in enumerate(messages):
        if message["role"] != "user":
            continue
        content = message["content"].strip()
        choice = _CHOICE.fullmatch(content)
        if choice:
            content = (choice[2] or "").strip()
            if not content and i:
                meta = messages[i - 1].get("metadata") or {}
                if meta.get("waiting_for_slot") and meta.get("need_slots"):
                    options = meta["need_slots"][0].get("options") or []
                    content = next((opt["label"] for opt in options if opt["key"] == choice[1].upper()), "")
        if content and content != "其他情况" and not _SKIP.fullmatch(content) and not _GREETING.fullmatch(content):
            turns.append(content)
    return turns


def _checked_session(user_id: int, session_id: str) -> str:
    session = get_session_store().get(session_id, user_id)
    if not session:
        raise AppError("会话不存在", 404)
    return session["id"]


def preview(user_id: int, session_id: str) -> MatterPreview:
    sid = _checked_session(user_id, session_id)
    messages = get_session_store().messages(sid, user_id)
    state = slots.get_session_slots(sid)
    # 尾部寒暄可能重置了问答服务的话题偏移。先截断，再按旧会话规则恢复最后一个实质话题。
    end = len(messages)
    for i in range(len(messages) - 1, -1, -1):
        if messages[i]["role"] != "user":
            continue
        if not _GREETING.fullmatch(messages[i]["content"].strip()):
            break
        end = i
    messages = messages[:end]
    start = state["slots"].get("_start")
    scene = state.get("scene") or ""
    if not isinstance(start, int) or not 0 <= start < end:
        start, scene = 0, ""
        for i, message in enumerate(messages):
            if message["role"] == "user":
                reply = messages[i + 1] if i + 1 < end else {}
                selected = (reply.get("metadata") or {}).get("scene") if reply.get("role") == "assistant" else None
                scene, reset = slots.resolve_topic(message["content"], selected, scene)
                if reset:
                    start = i

    turns = _user_turns(messages[start:])
    if not turns:
        raise AppError("当前会话没有可整理的用户陈述", 400)

    text = "\n".join(turns)
    scene = scene or slots.detect_scene(text) or "其他咨询"
    title = _title(scene, text)
    key = "社保缴费" if title == "劳动用工 · 社保缴费" else scene
    if title == f"劳动用工 · {wage_gap.CLAIM}":
        key = wage_gap.CLAIM
    materials, todos = _CHECKLISTS.get(key, _CHECKLISTS["其他咨询"])
    summary, claims = _summarize(turns, scene)
    if not (summary or claims):
        raise AppError("请先在会话中描述具体情况", 400)
    meta = PersonalMatterMeta(
        session_id=sid,
        summary=summary,
        claims=claims,
        monthly_wage=_monthly_wage(text),
        materials=[ChecklistItem(label=label) for label in materials],
        todos=[PersonalTask(label=label) for label in todos],
    )
    return MatterPreview(title=title, cause=scene, meta=meta)


def _validated_meta(raw: dict) -> PersonalMatterMeta:
    try:
        return PersonalMatterMeta.model_validate(raw)
    except ValidationError as exc:
        raise AppError("请检查来源会话、摘要、诉求、月薪、清单和事件日期", 400) from exc


def _check_fields(title: str, status: str) -> None:
    if not title.strip():
        raise AppError("案件标题不能为空", 400)
    if status not in {"open", "closed"}:
        raise AppError("无效的案件状态", 400)


def create(user_id: int, body: MatterCreate) -> dict:
    _check_fields(body.title, body.status)
    meta = _validated_meta(body.meta)
    with _create_lock:
        meta.session_id = _checked_session(user_id, meta.session_id)
        if repo.has_session_matter(user_id, meta.session_id):
            raise AppError("此会话已有案件，请在我的案件中查看", 409)
        return repo.create_matter(
            user_id, title=body.title.strip(), cause=body.cause, role_mode="user",
            status=body.status, meta=meta.model_dump(exclude_none=True),
        )


def checked_update(existing: dict, fields: dict) -> dict:
    """来源不可通过更新/改角色替换。删除原会话后保留独立可编辑的案件。"""
    personal = existing["role_mode"] == "user"
    mode = fields.get("role_mode") or existing["role_mode"]
    if personal != (mode.strip().lower() == "user"):
        raise AppError("不能更改个人案件与专业案件的类型", 400)
    if not personal:
        return fields
    changes = {k: v for k, v in fields.items() if v is not None and k != "role_mode"}
    _check_fields(changes.get("title", existing["title"]), changes.get("status", existing["status"]))
    if "meta" in changes:
        before = existing["meta"]
        after = _validated_meta({**before, **changes["meta"]})
        if before.get("session_id") != after.session_id:
            raise AppError("不能更换案件的来源会话", 400)
        changes["meta"] = after.model_dump(exclude_none=True)
    return changes
