"""按待核实的事实组合可用记录。只提供整理本人材料的方法，不判断法律责任。"""
from __future__ import annotations

import re
from typing import Literal, get_args


FactTask = Literal["在场", "付款", "交付", "约定", "工作", "损坏", "发布", "通知", "身份", "返还物品", "伤情", "行驶经过", "规则"]
TASK_PROMPT = (
    "task 只根据当事人的实际问题选择需要核实的事实类型，再考虑能否引用。"
    "不知道对方依据什么指认、需要核实某人当时在哪里或是否做过某事，选在场。"
    "其他可选值为" + "、".join(get_args(FactTask)[1:]) +
    "。按最需要证明的事实分类。比如对方否认收到现金选付款，网络传播选发布。一般法律问题选规则。"
    "即使 sources 为空也可以选 task。不得输出解释。"
)

# 每一类记录可支持多种事实。只推荐还能核对的渠道，不把线索说成定论。
_RECORDS = {
    "影像": ("监控|录像|摄像头|视频|行车记录仪", "本人已有的现场影像和原始拍摄时间"),
    "通行": ("门禁|进出记录|出入记录", "本人门禁或进出登记"),
    "出行": ("行程|乘车记录|车票|打车记录", "本人乘车、打车或停车记录"),
    "考勤": ("考勤|打卡", "打卡或考勤记录"),
    "排班": ("排班|班次表", "排班表"),
    "支付": ("银行流水|转账记录|转账凭证|支付记录|付款记录|缴费记录|刷卡记录", "本人银行流水或支付平台账单"),
    "票据": ("发票|收据|小票|票据|纸质凭证|缴费单|缴款单", "收据或电子发票"),
    "诊疗": ("诊断书|诊断证明|病历|检查报告", "就诊时的诊断或检查记录"),
    "见证": ("目击者|证人|人证|人看到|人看见|人在场", "当时见过你或亲眼看到经过的人"),
    "通话": ("通话记录|电话记录", "本人通话的时间记录（只能辅助核对时间）"),
    "沟通": ("聊天记录|微信记录|聊天截图|聊天|短信|群里通知|群通知", "完整的消息记录"),
    "录音": ("录音", "自己已合法持有的原始录音"),
    "书面": ("合同|协议|借条|欠条|书面约定", "双方确认过的书面约定"),
    "订单": ("订单|购买记录", "平台订单或商家留存的交易明细"),
    "签收": ("签收单|签收记录|快递单|物流记录", "物流轨迹和签收时间"),
    "交接": ("交接单|验收单|交接记录|收货单|送货单", "交接清单或验收记录"),
    "照片": ("照片|相片|拍照", "事前和事后照片的原始文件"),
    "维修": ("维修单|维修记录|报修记录|工单", "报修工单和维修明细"),
    "包装": ("包装|外箱|快递箱", "外包装上的运单标识、破损处和内衬状况"),
    "文书": ("文书|决定书|通知书", "文书原件或经办方可提供的副本"),
    "工作": ("工作记录|工作邮件|工作成果", "工作任务、交付成果或工作邮件"),
    "工资": ("工资条|工资单", "工资条或薪酬明细"),
    "登记": ("登记记录|登记表|访客记录", "可请经办方核对的登记时间或受理编号"),
    "网页": ("截图|网页|链接|原帖", "仍可访问的原始页面、网址和发布时间"),
    "平台": ("投诉记录|平台回执", "平台投诉或申诉回执"),
    "账号": ("登录记录|登录日志", "自己账号的登录时间、设备和安全提醒"),
    "送达": ("回执|签收凭证", "送达回执或领取凭证"),
}
_SOURCES = {
    "返还物品": "交接 照片 沟通 见证",
    "伤情": "诊疗 交接 见证 沟通 影像",
    "行驶经过": "影像 照片 见证",
    "在场": "影像 通行 出行 支付 见证 考勤 通话 登记",
    "付款": "支付 票据 沟通 订单 见证",
    "交付": "签收 交接 订单 沟通 支付 见证",
    "约定": "书面 沟通 支付 交接 录音 见证",
    "工作": "考勤 工作 支付 沟通 工资 见证",
    "损坏": "照片 交接 见证 沟通 维修",
    "发布": "网页 平台 沟通 见证",
    "通知": "送达 签收 沟通 登记 通话",
    "身份": "账号 平台 登记 沟通 支付",
}
_METHOD = {
    "返还物品": "先以品牌、型号或独有特征确定是哪件物品，再分别核对交给谁、是借用还是赠与、是否约过归还时间。购买凭证和实际交接是两件事。",
    "伤情": "将交接前的状态、谁在照看、首次发现受伤和就诊的时间分开记录。诊疗结果可以帮助核对伤情，受伤时间和原因还要另行核实。",
    "行驶经过": "先画出车道、行驶方向和碰撞位置，标出各车碰撞前后的路线和接触部位。单看剐蹭位置还不能还原哪辆车先变道。",
    "在场": "先确定需要核对的时段和地点，把当时在哪里、做了什么和能相互印证的记录逐项对应。时间记不准就标明大概范围。",
    "付款": "按每笔款项核对付款时间、金额、收款方和用途。账单能说明钱付给了谁，款项用途还要另找记录印证。",
    "交付": "分别核对交给了谁、何时收到、实际收到什么。签收时间和包裹内容要分开核实。",
    "约定": "把有争议的那项约定单独写出来，核对双方当时怎样确认、后来实际怎样履行。自己的回忆和对方确认过的内容要分开。",
    "工作": "按争议日期列出谁安排工作、你做了什么、何时交付和收到多少钱，分别找能对应的记录。",
    "损坏": "先比对交接前后的状态、首次发现问题的时间和维修情况。维修金额和损坏原因要分别核实。",
    "发布": "区分谁发布了什么、何时发布、哪些人实际看到了。保留完整上下文，避免为取证继续转发隐私内容。",
    "通知": "把作出通知、寄出、实际收到分成三个时间点，核对文书名称和接收人。日期不明的先向经办方核实。",
    "身份": "核对发生争议的操作时间、账号和设备。本人没有进行的操作，尽快向相应平台反映并请求保留记录。",
}
# 从核对事实转到核对渠道。追问下一步时，不再重复第一轮的清单。
_CONTACT = {
    "返还物品": "向实际接收人确认物品目前由谁保管，提出具体的交还时间和方式。若对方否认借用，请其说明当时为什么接收和现在不归还的原因。",
    "伤情": "向当时负责照看的人核对交接和异常记录，再向接诊机构核对初次就诊时间与检查结果，分开记下各方说法。",
    "行驶经过": "把路线草图和愿意说明经过的目击者线索交给处理事故的交警。请目击者独立说明所在位置、视线和亲眼看到的先后顺序。",
    "在场": "先向提出质疑的人确认具体时段、地点和指认依据，再请场所管理方核对该时段仍留存的记录。只询问与你本人有关的部分。",
    "付款": "先向收款方核对款项用途和已收金额，列明哪几笔仍有分歧。若是电子支付，可在付款平台按日期和交易对象查询明细。",
    "交付": "先请交付方明确能否履行、预计时间和交接方式。对方称已交付的，请其说明交给了谁、何时何地交接。",
    "约定": "把你记得的具体条件逐条发给对方核对，请对方指出哪一项有异议，并保留完整回复。没有回复的部分单独标记为未确认。",
    "工作": "先找安排工作的人核对实际出勤和任务完成情况，再向负责发薪的人核对应发、实发和差额。逐项写清争议月份并保留答复。",
    "损坏": "请对方说明何时发现问题、当时如何检查、费用怎样计算。对有争议的部分，可请经手人回忆交接时的具体状况。",
    "发布": "在原平台查看隐私投诉或举报入口，说明原帖和转发的关系、要求处理的内容和范围，保存受理编号，避免在公开评论里重贴原内容。",
    "通知": "先联系发文单位，说明收到的大致日期和送达方式，询问如何核对文号、取得副本和确认办理期限，记录答复时间。",
    "身份": "先从官方入口联系平台，说明哪次操作有异议，请平台协助核对设备和操作时间，保存处理编号。",
}
_PROGRESS = re.compile(r"下一步|接下来|然后呢|找谁|找哪|去哪|先干|先做|(?:还有|别的|其他).{0,5}办法|还能.{0,5}什么|怎么办才好")
_SIGNALS = (
    ("行驶经过", r"变道|并线|逆行|超车|闯红灯|让行|车道|转弯|两车剐蹭"),
    ("伤情", r"受伤|伤情|伤势|受了伤|骨折|诊断书"),
    ("身份", r"冒用|盗号|盗刷|冒名|盗用|非本人操作|泄露|信息发出去|账号操作"),
    ("发布", r"造谣|发到|发布|发帖|网暴|散布|朋友圈|诽谤|转发|原帖|社交平台"),
    ("损坏", r"损坏|损伤|划痕|剐蹭|刮[坏花蹭]|弄坏|撞坏|毁损|漏水|砸坏|摔坏|破损|碎了|交接.{0,10}拍照|卫生|清洁费"),
    ("工作", r"加班|考勤|工资|劳务|上班|雇佣|劳动关系|工钱|打卡|排班"),
    ("通知", r"送达|通知书|处罚决定|收到决定|邮寄|行政处罚|复议|文书"),
    ("交付", r"签收|交货|交付|发货|收货|快递|包裹|物流|未收到货|买家.{0,8}没收到"),
    ("付款", r"借钱|借条|还钱|还款|欠款|借款|借.{0,12}[元钱块万千]|付[款过了]|转账|转了|交了钱|退款|退钱|收钱|押金|货款|消费|学费|缴费|医疗费|抚养费|收费|管理费|余额|充值|储值"),
    ("返还物品", r"借给|借用|借走|归还|返还物品|拿走不还"),
    ("约定", r"口头|约定|承诺|答应|说好|合同|协议|反悔"),
    ("在场", r"在场|行踪|监控|摄像头|录像|事发|目击|清白|冤枉|没做过|不是我|去过|到场|没去|出席|缺席|缺勤|旷课|没来"),
)
_ACCUSATION = re.compile(
    r"诬陷我|冤枉我|我被冤枉|栽赃|指认我|被指控|被怀疑|自证清白|"
    r"(?:说|怀疑|咬定|认定|诬蔑|污蔑|指责|指控|赖|指着).{0,6}(?:我|本人|孩子|家人).{0,8}"
    r"(?:偷|拿了|拿走|盗|碰了|打了|弄坏|弄丢|损坏|划|砸|撞|刮|骗|干的|做的|拿的|捡了|泄露)"
)
_POLICE = re.compile(r"报[了过]?警|报案|公安|派出所|民警|警察|警局")
_TIME = re.compile(r"(?:昨晚|昨天|今天|前天|晚上|下午|上午|凌晨|中午|早上)?[一二两三四五六七八九十\d]{1,3}(?:点|时|[:：]\d\d)|时间(?:是|段是)|不知道时间|没说时间|时间不清楚")
_PROOF = re.compile(r"自证|举证|取证|找证据|证明自己|证明清白|怎么.{0,6}证明|如何.{0,6}证明|怎么.{0,4}留证|(?:拿|用)什么(?:来)?(?:证明|说明)|没有证据|没证据|哪些.{0,4}证据|证据.{0,4}(?:找|收集|保留)|(?:保存|保留|准备|收集|留存)(?:些|点)?(?:什么|哪些)")
_NEG = r"没(?:有|了|装|人|留|保存|拍|开|签)?|无|缺少|找不到|拿不到|查不到|丢了|不提供|不让看|不给|调不到|看不到|删了|未保存|未签"
_LOST = r"丢了|丢失|找不到|找不着|不见了|删[除掉了]|已删|过期|损坏|坏了|没了|被覆盖|覆盖了|调不到|拿不到|没有|没保存|不让看|没留|没装|没开|没签"


def reports_record(message: str) -> bool:
    return bool(available_records(message))


def available_records(message: str) -> list[str]:
    absent = missing_records(message)
    return [key for key, (pattern, _) in _RECORDS.items()
            if re.search(rf"(?:还有|只有|有|找到|保留|拿到|能提供|查到|只剩).{{0,7}}(?:{pattern})|(?:{pattern})(?:还在|能查到|找到了)", message)
            and key not in absent]


def missing_records(text: str, previous: set[str] | None = None) -> set[str]:
    """按最靠后的明确陈述更新可用性，不因后续提及同一种材料就视为已找到。"""
    unavailable = set(previous or ())
    for clause in re.split(r"[，。！？,;；\n]|但是|不过|后来|现在", text):
        for name, (pattern, _) in _RECORDS.items():
            if not re.search(pattern, clause):
                continue
            if re.search(rf"(?:{_NEG}).{{0,5}}(?:{pattern})|(?:{pattern}).{{0,5}}(?:{_LOST})", clause):
                unavailable.add(name)
            elif re.search(rf"(?:找到了|查到了|拿到了|恢复了|有了)(?:原来的)?(?:{pattern})|(?:{pattern})(?:找到了|恢复了|拿到了)", clause):
                unavailable.discard(name)
    return unavailable


def asks_for_proof(text: str) -> bool:
    return bool(_PROOF.search(text))


def needs_help(text: str) -> bool:
    return bool(asks_for_proof(text) or _ACCUSATION.search(text) or _POLICE.search(text))


def new_dispute(message: str, state: dict) -> bool:
    """未归入业务场景的不同纠纷也需要隔离，避免把新的当事人当成补充证据。"""
    old = (state.get("_proof") or {}).get("task")
    if not old or not re.match(r"^(?:我(?:的)?|一个|有个)?(?:朋友|同学|房东|邻居|店家|同事|老板|买家|卖家|客户|室友|商家|公司|亲戚)", message):
        return False
    if not re.search(r"怎么|如何|怎么办|[？?]", message):
        return False
    current = next((key for key, pattern in _SIGNALS if re.search(pattern, message)), None)
    return bool(current and current != old and not _ACCUSATION.search(message))


def record_conflict(item: str, absent: set[str]) -> bool:
    return any(k in _RECORDS and re.search(_RECORDS[k][0], item) for k in absent)


def next_action(text: str, task: str, previous: str) -> str:
    """优先解决上一轮还没做的事。没有足够线索时，不自行假设交易、责任或当事人。"""
    category = task if task in _CONTACT else next((k for k, pat in _SIGNALS if re.search(pat, text)), "")
    if category:
        candidates = [_specific_step(text, text.rsplit("\n补充信息：", 1)[-1], category),
                      _CONTACT[category], _METHOD[category]]
        for step in candidates:
            if step and step not in previous:
                return step
    if re.search(r"不认|否认|不承认|没做|拒绝|不肯|不同意", text) and "明确否认的那一点" not in previous:
        return "把对方明确否认的那一点单独列出，区分双方承认的事实和仍有分歧的部分。向实际经手人核对当时的情况，注明答复时间和来源。"
    if re.search(r"没回复|不回|不理|失联|联系不上|拖着", text):
        return "先检查原来的请求有没有送达。把希望解决的事项和此前联系时间写在一起，通过原办理渠道查询进度，保存受理编号或发送状态。"
    return "先选出最影响处理结果的一项分歧，记下你亲历的经过和能核对它的人或机构。仍无法核实时，带着这项具体分歧和已有材料向专业人士咨询。"


def _specific_step(text: str, latest: str, category: str) -> str:
    # 一种记录可以对应多个待核事实。只有用户明确提到的用途才进入建议。
    if category == "行驶经过" and re.search("路过的司机|路人|目击|有人看到|证人", latest):
        return _CONTACT[category]
    if category == "工作" and re.search(r"入职|上班", text) and re.search(r"不肯签|没签|未签", text):
        return "先核对实际入职日期、最早一次工作安排和第一次发薪日期。把你提出签约的时间、经办人和单位的回复另外记下。"
    if category == "付款":
        if re.search(r"刷卡|银行卡付|扫码付|扫码支", latest):
            return "先查银行或支付平台账单里的交易日期、商户名称和金额，再与经办方核对这笔付款对应的具体项目，并询问能否补开交易凭证。"
        if re.search(r"余额|次卡|储值|充值", text):
            return "核对原收款商户和当前经营者的名称，按充值、每次核销和剩余余额列出明细，请门店说明旧记录如何查询、哪些金额有争议。"
        if re.search(r"怎么计算|明细|计算方式", latest) and "\n补充信息：" in text:
            return "保留通知的原始内容和发布时间，向收费方书面询问每项单价、数量和计费起止时间。请对方按你这期的实际用量或周期列一次算式，再与上期对照。"
        if "抚养费" in text:
            if re.search(r"找谁|找哪|去哪", latest) and "判决" in text:
                return "先向作出判决的法院核对判决是否生效、付款期限及可咨询的执行窗口。准备判决中关于抚养费的那一页和逐月欠付表，不要公开孩子的信息。"
            if re.search(r"转账|转了|转过|汇款|到账了?一笔", latest):
                return "把每笔转账对应到具体月份，核对备注和付款人。没有注明月份的先单列，避免把同一笔抚养费重复抵扣。"
            return "先按判决或协议核对每期抚养费的金额和付款日期，单列已付、未付及金额有争议的月份。"
        if re.search(r"医院|看病|就诊|医疗费", text):
            return "把手机中的缴费明细按就诊日期和科室保存，向医院收费窗口核对能否查询电子票据和费用清单，分开标记自付和已报销部分。"
        if re.search(r"收费|涨价|管理费|物业费", text):
            return "向收费方索取变更前后的单价、计费周期、调整依据和生效日期。把通知里的收费项目与上期实际账单逐项比对，先核对差额来自哪一项。"
        if re.search(r"学费|培训|课程", text):
            return "向机构核对原定开课日期、实际上课次数和未使用金额，要求说明退费金额的计算方式和处理时间。"
        if re.search(r"借|欠款|还钱|没还", text):
            return "把实际交付金额、收款方、约定还款日和已还款项逐笔列出。重点找对方确认借款用途、承诺归还或部分还款的记录。"
    if category == "发布" and "网页" in missing_records(text):
        return "原内容无法查看时，先保留自己能看到的转发来源、接收时间和完整对话。可请接收人自行保留原始记录，注明哪些是亲眼所见，避免再次传播。"
    if category == "损坏":
        if re.search(r"漏水|渗水|泡水", text):
            return "标记首次渗水的位置、范围和每次变化的时间。向到场查看的人核对报修工单、检查范围和是否查到漏点，把受损范围与漏水来源分开记录。"
        if re.search(r"原先|原来就|本来就|入住时|之前就", text):
            return "从接手时的状态查起，对照最早一次反映问题的日期、经手人的回复和此前维修记录。请在场的人独立回忆当时是否已有这处破损。"
        if re.search(r"租房|退房|房东|租赁", text):
            return "围绕退房时的现场状况，核对钥匙交还时间、验房时双方的反馈和房东首次提出扣款的时间。请房东逐项说明扣费项目及金额依据。"
        if re.search(r"商家|网购|快递箱|开箱", text):
            return "先保留商品和包装现状，把破损部位与外箱、内衬的位置对照。在订单售后里写清收到时的情况、发现时间和希望的处理方式，保留提交记录。"
    if category == "交付" and re.search(r"收货单|送货单|签收人", text):
        return "逐项核对单据上的交付日期、品名、数量、签收人与对应订单。签收人记不清时，再用运输记录和收货方的入库记录交叉核对，单据本身不能说明款项是否结清。"
    if category == "交付" and re.search(r"没(?:有)?约定|没写|没定", text):
        return "把没有明确约定的交付时间单独标出来。查看下单时的说明和对方后来承诺的时间，区分预计日期和双方实际确认的日期。"
    return ""


def practical_steps(text: str, hint: str, has_sources: bool, facts: dict) -> tuple[str, str] | None:
    """模型只能选待核实事实的类别，缺失材料、提醒和追问由服务端决定。"""
    latest = text.rsplit("\n补充信息：", 1)[-1]
    prior = facts.get("_proof", {}) if "\n补充信息：" in text else {}
    accused = bool(_ACCUSATION.search(text)) or prior.get("accused", False)
    police = bool(_POLICE.search(text)) or prior.get("police", False)
    absent = set(facts.get("_absent", [])) if "_absent" in facts else missing_records(text)
    known_time = bool(_TIME.search(text)) or prior.get("time", False)
    if not prior:
        facts.pop("_proof", None)
    progress = bool(_PROGRESS.search(latest))
    supplied = available_records(latest)
    explicit = asks_for_proof(latest) or (
        bool(missing_records(latest) - {"书面", "工资"})
        and bool("\n补充信息：" in text or re.search(r"怎么|如何|还有|有用|怎么办", latest))
    )
    advance = "\n补充信息：" in text and (progress or supplied or re.search(r"没(?:有)?约定|没说怎么|转账|转了|转过|还在|转发|有用吗|扫码付|刷卡付", latest))
    if re.search(r"原文|逐字|第.{1,8}条|旧版|修订前|全文", latest):
        return None
    category = next((key for key, pattern in _SIGNALS if re.search(pattern, text)), None)
    # 没有匹配到法律依据时也能按事实类别提供帮助。已有专门核对问题的场景优先走原流程。
    generic = not has_sources and (hint in _SOURCES or category in {
        "返还物品", "伤情", "行驶经过", "损坏", "发布", "身份"
    } or (category == "付款" and not re.search(r"借|押金|退货|退款|欠款", text)))
    if not (explicit or accused or police or advance or generic):
        return None
    if re.search("就诊|医院|医疗", text) and re.search(r"票据|收据|缴费|报销|发票", latest):
        category = "付款"
    elif accused and category not in {"发布", "身份", "损坏", "行驶经过"}:
        category = "在场"
    elif prior and (progress or supplied or missing_records(latest)) and prior.get("task") in _SOURCES:
        category = prior["task"]
    elif not category and hint in _SOURCES:
        # 模型类别不能单独引入账户、交易、合同等背景，至少要有一条相符的用户线索。
        if any(re.search(_RECORDS[k][0], text) for k in _SOURCES[hint].split()):
            category = hint
    if not category:
        if police and not accused:
            return ("先区分对方说要报警、已经报警和民警已联系你。保留对方的原话和已有记录。如果民警联系你，如实说明亲历的情况，不清楚的不要猜。",
                    "对方说要报警是因为什么事情？" if not prior else "")
        elif explicit:
            return ("先分清要说明的是当时在哪里、款项是否支付，还是双方约定了什么。不同事实需要不同的记录来核对。",
                    "对方具体质疑的是哪件事，你手头还保留了什么？")
        else:
            return None
    # 只在当前话题记住类别和缺口，不存原话、账号或位置。
    facts["_proof"] = dict(absent=sorted(absent), task=category, police=police, accused=accused, time=known_time)
    parts = []
    specific = _specific_step(text, latest, category)
    if progress and not police:
        step = specific if specific and "找" in latest else _CONTACT[category]
        return step, ""
    if supplied:
        parts.append("先从" + "、".join(_RECORDS[k][1] for k in supplied[:2]) +
                     "中核对时间和经手方，区分能直接确认的事实和仍需旁证的部分。")
    work_alibi = category == "在场" and re.search(r"当时.{0,8}(?:上班|公司|单位|工作)|正在上班", text)
    if work_alibi:
        parts.append("你提到当时在工作。尽量用那段时间实际发生的工作活动核对位置，排班表只能说明计划安排。")
    elif accused:
        if "影像" in absent and "影像" not in prior.get("absent", []):
            parts.append("没有监控也可以核对其他线索。缺少录像本身，不能说明事情是你做的。")
        elif _POLICE.search(latest):
            parts.append("对方提出报警不等于指认已经得到证实。先保留对方的原话，不需要跟对方争吵。")
        elif not prior:
            parts.append("先把对方的指认和你亲历的事实分开。可以平静地说“我不同意这个说法，请说清事情发生的时间、地点和依据。”")
    if police and (not prior.get("police") or _POLICE.search(latest)):
        parts.append("如果民警联系你，如实说明亲历的情况，不清楚的不要猜。核对笔录后再签字，有出入就提出更正。")
    if category == "在场" and known_time:
        parts.append("围绕你提到的时段，分别找事发前、当时和之后的记录，标出还有哪段时间无法核实。")
    elif not (police and not explicit and prior):
        parts.append(specific or _METHOD[category])
    options = _SOURCES[category].split()
    if not re.search(r"商家|订单|店铺|网购|买卖|下单|购买|电商", text):
        options = [k for k in options if k != "订单"]
    if work_alibi:
        options = [k for k in ("考勤", "工作", "通行", "见证", "出行") if k not in absent]
    elif category == "在场" and "影像" in absent:
        options.sort(key=lambda k: k not in {"通行", "出行", "支付", "见证"})
    if category == "付款" and re.search("现金|现钞|给的现钱", text):
        options = [k for k in ("沟通", "见证", "票据") if k not in absent]
        parts.append("如果有取现记录，它只能说明取过钱，还要找能说明现金交给谁的线索。")
    options = [k for k in options if k not in absent and k not in supplied]
    if prior and not (police or accused):
        unseen = [k for k in options if k not in prior.get("suggested", [])]
        if unseen:
            options = unseen
        elif options:
            if _CONTACT[category] not in parts:
                parts.append(_CONTACT[category])
            options = []
    if options and not (prior and _POLICE.search(latest) and not explicit) and not (specific and not explicit):
        parts.append("可以逐项核对" + "、".join(_RECORDS[k][1] for k in options[:4]) + "。")
        facts["_proof"]["suggested"] = sorted(set(prior.get("suggested", [])) | set(options[:4]))
    elif not options and _CONTACT[category] not in parts:
        parts.append("这些记录都无法取得时，把能确认的事实和记不清的部分分开记下，标明哪一段还需要向经办人核实。")
    if (not police and not accused and not specific and not supplied
            and re.search(r"怎么办|怎么处理|如何处理|怎么解决|咋办|怎么维权", latest)
            and category not in {"身份", "在场"}):
        parts.insert(1, _CONTACT[category])
    if police:
        parts.append("把能核实的线索交给民警，说明每条记录能证明什么。不要让别人照着你的说法作证。")
    else:
        parts.append("保留原件和完整上下文，不补造或改写记录。")
    prompt = ""
    if category == "在场" and not known_time:
        prompt = "对方说事情发生在哪一天、大约几点？" if accused else "你想核对的是哪一天、哪个时段的情况？"
    elif category == "在场" and not re.search(r"当时我|我当时|我在|我没去|我不在|我一直在", text):
        prompt = "那段时间你在哪里，有哪些记录能和你的回忆对上？"
    elif accused and not re.search(r"亲眼|猜的|怀疑|听说|转述|依据是|凭什么", text):
        prompt = "对方是说自己亲眼看见了，还是根据别的情况推测的？"
    return "\n\n".join(parts), prompt
