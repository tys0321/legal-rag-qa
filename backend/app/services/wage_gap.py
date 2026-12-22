"""实发工资争议。分开记录用户陈述的月薪、到账金额、扣款原因和要求。"""
from decimal import Decimal
import re

CLAIM = "工资少发或扣款"
_PAY = r"(?:工资|月薪|薪水|薪资|工钱|底薪|薪酬|劳动报酬)"
_REDUCED = re.compile(
    rf"(?:克扣|扣除|扣了?|扣发|少发|少给|少付|少算|少结|拖扣|压低|降低|降了).{{0,8}}{_PAY}"
    rf"|{_PAY}.{{0,10}}(?:被扣|扣了|扣除|克扣|少了|少给|少发|少算|没发够|没给够|没发全|只发|只给|只拿到|没足额|不足额|不对)"
    r"|欠发工资|降薪|工资差额|扣薪|扣钱|少给了?我.{0,5}块钱"
)
_AMOUNT = (r"\s*[:：]?\s*(\d{1,3}(?:,\d{3})+|\d{1,8})(\.\d{1,2})?([千万]?)(?:元|块钱|块)?"
           r"(?![.,，]\d|到(?!账|手)|[\d千万元%％美至~～\-kK])")
MONTHLY_LABEL = r"(?:月薪|每月工资|工资每月|(?<![上本下当首次个零一二两三四五六七八九十\d])月工资)"
_RATE = re.compile(rf"(?:{MONTHLY_LABEL}|一个月|每个月|每月)(?:是|为|有|给我|给|拿|发)?" + _AMOUNT)
_PAID = re.compile(r"(?:到手|实发(?:工资)?|实际(?:收到|拿到|发了?|到账)|到账|只(?:发|给|拿到|收到|打)|才(?:发|给|拿到)|发给我)(?:了|才|就|只有|仅有|是|为|有|只给|只有了)?" + _AMOUNT)
_GOAL = re.compile(r"^(?:我|本人)?(?:把|让|要求|希望|想|要|补发|补齐|补足).{0,12}(?:工资|工钱|差额|少发|扣的).{0,8}(?:发给我|补齐|发足|给我|结清|补上)|^(?:补发|补齐|补足)(?:工资|差额|工钱)|^(?:工资|工钱).{0,6}正常发")
_REASON = re.compile(r"没(?:有)?(?:给|发|提供)?(?:我)?(?:工资条|明细|工资单|解释|说明)|未说明|不清楚|不知道|没说|不肯说|因为|理由是|说是|按出勤|按天算|罚款|迟到|缺勤|事假|个税|代扣|扣了社保|绩效没发|试用期打折|底薪加提成")


def _amount(pattern: re.Pattern, text: str) -> str:
    found = {Decimal(m[1].replace(",", "") + (m[2] or "")) * {"千": 1000, "万": 10000}.get(m[3], 1)
             for m in pattern.finditer(text)}
    if len(found) != 1:
        return ""
    return format(found.pop().normalize(), "f")


def remove_superseded(text: str, changes: dict, *, marker: str = "…") -> str:
    """只移去更正前的对应金额，保留同一句的争议和其他数值。"""
    for key, pattern in (("pay_received", _PAID), ("pay_rate", _RATE)):
        if changes.get(key) and _amount(pattern, text) != changes[key]:
            text = pattern.sub(lambda m: m[0][:m.start(1) - m.start()] + marker, text)
    return text


def extract(text: str) -> dict[str, str]:
    facts = {}
    wage = bool(re.search(_PAY, text))
    if _GOAL.search(text) and not re.search(r"不想|不需要|不要求", text):
        facts["pay_request"] = text[:160]
    rate, paid = _amount(_RATE, text), _amount(_PAID, text)
    if re.search(r"假设|如果|比如|大约|大概|左右|同事|朋友", text):
        rate = paid = ""
    gap = bool(rate and paid and Decimal(rate) > Decimal(paid))
    if (_REDUCED.search(text) and (wage or re.search(r"公司|老板|单位|降薪|扣薪", text))) or (
        gap and (wage or re.search(r"老板|单位|公司|入职|上班|说好|约定", text))
    ):
        facts["claim"] = CLAIM
    if rate and (wage or gap):
        facts["pay_rate"] = rate
    if paid:
        facts["pay_received"] = paid
    if _REASON.search(text) and not re.search(r"没说好", text):
        facts["pay_reason"] = text[:160]
    return facts


def difference(facts: dict) -> str:
    rate, paid = facts.get("pay_rate", ""), facts.get("pay_received", "")
    if not all(isinstance(n, str) and re.fullmatch(r"\d{1,13}(?:\.\d{1,2})?", n) for n in (rate, paid)):
        return ""
    gap = Decimal(rate) - Decimal(paid)
    if gap <= 0:
        return ""
    return f"你提到的月薪是 {rate} 元，实际到账 {paid} 元，两者相差 {gap:f} 元。"


def question(facts: dict) -> dict:
    return {
        "key": "pay_reason",
        "prompt": difference(facts) + "工资条上怎么列的，或者单位怎么解释这笔差额？",
        "options": ["没有工资条，单位也没解释", "列了扣款或罚款", "说是按出勤天数或试用期工资算的"],
    }


def step(facts: dict) -> str:
    reason = facts.get("pay_reason", "")
    if re.search(r"出勤|按天|试用期|缺勤|事假", reason):
        action = "请单位列出计薪起止日、实际出勤天数、日工资和适用的工资标准，与入职日期、考勤和合同约定逐项核对。"
    elif re.search(r"罚款|扣款|迟到|绩效", reason):
        action = "请单位逐项写明扣款金额、计算方法和依据，保留相关通知、考勤和工资明细。"
    else:
        action = "可以直接向单位提出：“请提供这次发薪的计薪起止日、出勤天数、应发工资、各项扣款和实发金额，并说明计算依据。”"
    evidence = "劳动合同" if str(facts.get("has_contract", "")).startswith("已签") else "谈薪聊天记录或录用通知"
    return (difference(facts) + "先核对是否算满一个计薪月，以及税前工资和到手金额的区别，不能直接把差额认定为欠薪。"
            + action + f"保留{evidence}和到账流水，核对后如有少发，再要求补齐。")
