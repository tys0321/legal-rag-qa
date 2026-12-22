"""多轮槽位引导：识别 MVP 场景并追问缺失要素（ABCD 选项）。"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.core.config import PROJECT_ROOT
from app.repositories import database as db
from app.services import wage_gap
from app.services.router import route_query

_SCENES_PATH = PROJECT_ROOT / "configs" / "scenes.json"
_SCENES: list[dict] | None = None

_OPTION_KEYS = ("A", "B", "C", "D")
_OTHER_LABEL = "其他情况"
# 这些词单独出现不能确定业务场景。尤其不能据此启动一整套问卷。
_AMBIGUOUS = {"物业", "中介", "保险", "赔偿", "伤残", "人伤", "履行", "仲裁", "拖欠", "政府", "不动", "消费", "欺诈"}
_DISMISSAL = re.compile(
    r"辞退|解除劳动(?:关系|合同)|违法解除|开除|裁员|炒(?:了|我|我了)?鱿鱼|被(?:公司|老板|单位)?(?:辞了|裁了)"
    r"|(?:公司|老板|单位|主管|人事).{0,10}(?:不要我了|让我走人|不用来(?:上班)?了|不让我上班)"
)
_DURATION = r"(?:\d+(?:\.\d+)?|[一二两三四五六七八九十半]+)"
_SIGNED = r"(?:签了|签过|签订了|已签订?|有)(?:一份)?(?:书面)?"
_UNSIGNED = r"(?:(?:未|没|没有)(?:签(?:订|过)?|订立)?|不给签|不肯签|无)(?:书面)?"

_INSURANCE_RECORD = {
    "key": "insurance_record",
    "prompt": "这家单位的社保缴费记录是哪种情况？还没查过也可以直接选。",
    "options": ["入职至今都没查到缴费记录", "之前交过，后来有月份断缴", "还没查过缴费记录"],
}


def load_scenes() -> list[dict]:
    global _SCENES
    if _SCENES is None:
        if _SCENES_PATH.exists():
            data = json.loads(_SCENES_PATH.read_text(encoding="utf-8"))
            _SCENES = list(data.get("scenes") or [])
        else:
            _SCENES = []
    return _SCENES


def detect_scene(question: str) -> str | None:
    """仅在 MVP 已激活且配置了关键词的场景中识别。"""
    from app.services.scenes_catalog import is_active

    q = question or ""
    if is_active("婚姻家事") and re.search(r"抚养|离婚|彩礼|继承|赡养|家暴", q):
        return "婚姻家事"
    if is_active("房屋租赁") and re.search(r"租赁合同|租房合同|房东|租客|租金|押金|租约|转租", q):
        return "房屋租赁"
    if is_active("行政诉讼") and re.search(r"行政机关|行政强制|行政复议|行政决定|政府信息公开", q):
        return "行政诉讼"
    if is_active("交通事故") and re.search(r"交通事故|被(?:汽?车|电动车)?撞|车祸|追尾|两车剐蹭|车辆碰撞|变道.{0,8}碰撞", q) and "工伤" not in q:
        return "交通事故"
    if is_active("劳动用工") and (re.search(r"月薪|欠薪|入职|辞退|劳动合同|工资|社会保险|社保|工伤|加班费|扣薪|工钱|薪资|薪水", q)
                             or _DISMISSAL.search(q) or re.search(r"上班.{0,16}合同|合同.{0,16}上班|老板.{0,6}让我滚", q)
                             or wage_gap.extract(q).get("claim")):
        return "劳动用工"
    if is_active("交通事故") and re.search(r"车祸|交通事故|交警|肇事|被(?:汽?车|电动车)?撞|追尾", q):
        return "交通事故"
    if is_active("消费维权") and re.search(r"网购|网上买|买到假货|商家|消费维权|退货退款", q):
        return "消费维权"
    best_id = None
    best_hits = 0
    for scene in load_scenes():
        sid = scene.get("id") or ""
        if sid and not is_active(sid):
            continue
        matched = {kw for kw in scene.get("keywords") or [] if kw in q}
        hits = len(matched) if matched - _AMBIGUOUS else 0
        if hits > best_hits:
            best_hits = hits
            best_id = sid
    return best_id if best_hits > 0 else None


def is_direct_lookup(question: str) -> bool:
    """法条、概念和规则查询直接作答，具体风险仍由风险层优先识别。"""
    q = question.strip()
    if re.search(r"(?:没|未|不|拒绝)(?:有)?(?:说明?|写明?|告知|提到|约定|明确).{0,5}(?:怎么|如何|是什么)", q):
        return False
    return (
        route_query(q) == "fast"
        or bool(re.search(r"第\s*[零〇一二三四五六七八九十百千万0-9]+\s*[条款章]", q))
        or bool(re.search(r"^(请问|请解释一下|请介绍一下|我想了解)?(什么是|何为|如何理解)", q))
        or bool(re.search(r"(是什么|指什么|定义|条件有哪些|怎么计算|如何计算|法条原文|怎么规定的)[？?。]?$", q))
    )


def should_guide(question: str, scene_id: str) -> bool:
    """明确的个案咨询才追问，不因为问句出现一个场景关键词就中断。"""
    if not get_scene(scene_id) or is_direct_lookup(question):
        return False
    if scene_id == "劳动用工" and wage_gap.extract(question).get("claim"):
        return True
    return bool(re.search(
        r"我|本人|怎么办|如何处理|怎么处理|维权|帮忙分析|公司.{0,12}(拖欠|辞退)|房东.{0,8}(拒退|不退)|月薪|签了|入职|花了|已付款|对方全责",
        question,
    ))


def resolve_topic(message: str, selected: str | None, previous: str) -> tuple[str, bool]:
    """识别新话题，避免将回答中的“合同”“赔偿”误认为切换到合同或交通场景。"""
    if is_direct_lookup(message) and not re.match(r"^(那|这笔|上述|刚才|本案|这种情况)", message):
        return "", True
    explicit = bool(re.search(r"换个问题|换个事|换个案|另一件事|另外一件事|新问题|新案子|再问一个|另外咨询|另(?:外)?一(?:家(?:公司|单位|店)|个(?:问题|案件|房东|订单|商家|合同))|换了家?公司", message))
    detected = detect_scene(message) or ""
    if previous and not selected and not explicit:
        if detected == "合同纠纷" and not re.search(r"买卖|定金|服务合同|合同纠纷", message):
            detected = ""
        if detected == "交通事故" and not re.search(r"车祸|交通事故|交警|肇事|撞|追尾", message):
            detected = ""
    current = selected or detected or ("" if explicit else previous)
    return current, explicit or bool(current and current != previous)


def extract_known_slots(scene_id: str, message: str) -> dict[str, str]:
    """从用户陈述抽取多个明确事实，不将拖欠时长误作工龄。"""
    facts = {}
    q = message.strip()
    if scene_id == "劳动用工":
        if re.search(rf"{_UNSIGNED}(?:劳动)?合同|合同(?:一直|还|也)?(?:没|没有|未)签|口头约定", q):
            facts["has_contract"] = "未签订书面劳动合同"
        elif re.search(rf"{_SIGNED}(?:劳动)?合同|合同(?:已经|也|都)?(?:签了|签过|已签)", q):
            facts["has_contract"] = "已签劳动合同"

        number = _DURATION
        tenure = re.search(rf"(?:工作|入职|上班|刚上|干|在职|任职|在公司|工龄)(?:了|满|已有|已经|有)?\s*((?:快|将近|差不多)?{number}\s*(?:年半?|个?月))", q)
        if tenure:
            facts["hire_date"] = tenure[1]

        pay = wage_gap.extract(q)
        if pay.get("claim") and "工伤" not in q and not _DISMISSAL.search(q):
            facts.update(pay)
        elif _DISMISSAL.search(q):
            facts["claim"] = "解除劳动关系或辞退"
        elif re.search(r"老板.{0,6}让我滚", q):
            facts["claim"] = "需确认单位是否要求离职"
        elif pay.get("pay_request") or re.search(r"欠薪|加班费|加班工资|(拖欠|欠发|未发|不发|没发|不给|没给|没拿到|没收到|拖着).{0,12}(工资|薪资|工钱)|(工资|薪资|工钱).{0,8}(拖欠|未发|没发|没给|不发|没到账|没收到)", q):
            facts["claim"] = "拖欠工资 / 加班费"
            if pay.get("pay_request"):
                facts["pay_request"] = pay["pay_request"]
        elif re.search(r"工伤", q):
            facts["claim"] = "工伤问题"
        elif re.search(r"社保|社会保险", q) and not re.search(r"社保卡|灵活就业|居民社保|城乡居民", q):
            facts["claim"] = "社保缴费"
            if re.search(r"没查过|未查询|还没查(?!到)|不知道怎么查|哪里查|怎么查", q):
                facts["insurance_record"] = "还没查过缴费记录"
            elif re.search(r"断缴|漏缴|少缴|少交|停缴|停交|缴费基数|查不到|查过|记录显示|没查到|从未交|一直没交|都没交|有缴费记录|未参保", q):
                facts["insurance_record"] = q[:160]
        elif re.search(r"社保卡|灵活就业|居民社保|城乡居民", q):
            facts["claim"] = "个人参保"
        elif re.search(r"主动离职|辞职|想离职", q):
            facts["claim"] = "主动离职"
        elif facts.get("has_contract") == "未签订书面劳动合同" and re.search(r"怎么办|维权|怎么处理|怎么赔", q):
            facts["claim"] = "未签劳动合同"

        wage = re.search(rf"(?:{wage_gap.MONTHLY_LABEL}|月收入)(?:是|为)?\s*((?:\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|{number})\s*(?:万|千)?元?)(?![.,，]\d|[\d美kK])", q)
        if wage:
            facts["monthly_wage"] = wage[1]
        arrears = re.search(rf"(?:拖欠|欠发|欠了|欠薪).{{0,8}}?({number}\s*(?:万|元|个月|月))", q)
        if arrears:
            facts["arrears"] = arrears[1]

    elif scene_id == "房屋租赁":
        if re.search(rf"{_UNSIGNED}(?:租房|租赁|房屋租赁)?合同|合同(?:还|也)?没签|口头租赁|口头约定", q):
            facts["has_lease"] = "未签书面租赁合同"
        elif re.search(rf"{_SIGNED}(?:租房|租赁|房屋租赁)?合同|合同(?:已经|也)?签了", q):
            facts["has_lease"] = "有书面租赁合同"
        if re.search(r"(拒退|拒不退|不退|不给退|拒绝退|扣了|扣除|扣押|要扣|扣着|要回).{0,8}押金|押金.{0,8}(不退|拒退|没退|被扣|扣除|不给|不还|不肯退|没还|只退)", q):
            facts["deposit"] = "押金被部分扣除" if re.search(r"一半|部分|只退", q) else "押金未退或被扣"
            facts["dispute"] = "押金退还"
        elif re.search(r"提前解约|提前退租|违约金", q):
            facts["dispute"] = "提前解约 / 违约金"
        elif re.search(r"维修|漏水|质量|损坏", q):
            facts["dispute"] = "房屋质量或维修"
        elif re.search(r"租期|租赁期限|续租", q):
            facts["dispute"] = "租期或续租"
        elif re.search(r"欠租|(?:拖欠|不交|没交|未交|拖着不付)(?:房租|租金)|(?:房租|租金)(?:未付|没付|没交|不交)", q):
            facts["dispute"] = "拖欠租金"
    elif scene_id == "婚姻家事":
        if re.search(r"没(?:有)?领证|未登记|没有登记|未婚|未领证", q):
            facts["married"] = "未登记"
        elif re.search(r"还没离婚|尚未离婚", q):
            facts["married"] = "婚姻存续中"
        elif re.search(rf"已(?:经)?离婚|离了婚|离婚后|(?<!同意)(?<!想)(?<!要)(?<!肯)离婚了|离婚{_DURATION}(?:年|个月)了|前夫|前妻", q):
            facts["married"] = "已离婚"
        elif re.search(r"已婚|婚姻存续|结婚了|我和(?:丈夫|妻子|老婆|老公)", q):
            facts["married"] = "婚姻存续中"
        children = re.search(r"没有?(?:孩子|子女)|无子女|无未成年子女|有未成年子女|子女已成年|(?:孩子|儿子|女儿)(?:今年|现在|才|刚满|已经)?\s*[0-9一二两三四五六七八九十]+岁", q)
        if children:
            facts["children"] = children[0]
        issue = re.search(r"家暴|赡养|继承|遗产|彩礼|抚养费?|探望|财产分割|分割(?:夫妻)?(?:共同)?财产", q)
        if not issue and facts.get("married") != "已离婚":
            issue = re.search(r"离婚|感情破裂", q)
        if issue:
            facts["issue"] = "分割财产" if issue[0].startswith("分割") else issue[0]
    elif scene_id == "合同纠纷":
        kind = re.search(r"买卖合同|服务合同|承揽合同|借款合同|装修合同|采购合同|供货合同|定金合同", q)
        breach = re.search(r"(?:未|没|不肯|不|迟延|拒绝|拒不)(?:按时|按约|如期)?(?:付尾款|给尾款|付款|交货|发货|施工|开工|干活|履行|退款|退定金)|货不对板|质量不符|单方解约|定金不退", q)
        evidence = re.search(
            r"没有凭证|没有证据|证据不足|(?:没有|有|留有|保留了?|保存了?)"
            r"(?:(?:书面)?(?:买卖|服务|承揽|借款|装修|采购|定金)合同|书面合同|聊天记录|转账记录|付款记录|转账凭证|付款凭证|收据|交货单)"
            r"|(?:转账记录|转账凭证|付款凭证|聊天记录)(?:都|还|都还)?在|有(?:收货单|送货单|签收单)", q,
        )
        for key, match in (("contract_type", kind), ("breach", breach), ("evidence", evidence)):
            if match:
                facts[key] = match[0]
    elif scene_id == "行政诉讼":
        act = re.search(r"行政处罚|行政许可|征收|信息公开|罚款决定书", q)
        if act:
            facts["act_type"] = act[0]
        when = re.search(
            r"今天|昨天|前天|上周|上个月|去年|[零一二两三四五六七八九十百半\d]+个?(?:天|周|月|年)(?:前|了)"
            r"|\d{4}[年./-]\d{1,2}[月./-]\d{1,2}日?", q,
        )
        if when:
            facts["timeline"] = when[0]
    elif scene_id == "消费维权":
        # 优先找明确的成交/支付金额，索赔数额不能当作购买金额。
        paid = re.search(
            r"(?:花了|花费|支付了?|实付|付了|付款|售价|订单金额|消费了?|购买了?|网购了?|价格)"
            r"(?:为|是|共计|[:：])?\s*(\d+(?:\.\d+)?\s*万?(?:元|块钱?))", q,
        )
        if paid:
            facts["product"] = paid[1]
        missing_proof = re.search(r"(?:没有|未保留|没留)(?:任何)?(?:购物|付款|支付|交易)?(?:凭证|证据|记录|小票|发票)|凭证丢了", q)
        if missing_proof:
            facts["proof"] = missing_proof[0]
        else:
            proof = re.search(
                r"(?:有|留存了?|保留了?|保存了?|提供了?|留着|还有)(?:购物|付款|支付|交易|消费)?"
                r"(?:凭证|记录|证据|聊天记录|订单|截图|小票|发票|收据|鉴定报告|转账记录)"
                r"|(?:订单|付款记录|转账记录|小票|发票|聊天记录)(?:都|还|都还)?在", q,
            )
            if proof and not re.search(r"没(?:有)?|无|未|是否|有没", q[max(0, proof.start()-2):proof.start()]):
                facts["proof"] = proof[0]
        demand = re.search(r"(?<!不)(?:希望|想要?|要求|请求|主张|申请|打算|我要|只要|只求)(?:商家)?(退货退款|退货|退款|换货|赔偿|三倍赔偿|协商解决|退钱|把钱退回来|拿回货款)", q)
        if re.search(r"(?:换货|要求换|想换|换一个|重新发货)", q) and not re.search(r"不(?:想|要求)?换", q):
            facts["demand"] = "换货"
        elif demand:
            facts["demand"] = demand[1]
        elif re.search(r"商家(?:一直)?(?:不给|拒绝|不肯)退(?:钱|款)", q):
            facts["demand"] = "退款"
    elif scene_id == "交通事故":
        liability = re.search(
            r"(?:我方?|对方|双方)(?:被认定为|承担|负|是|为)?(?:全责|主责|次责|无责|主要责任|全部责任|同等责任)"
            r"|同等责任|责任各半|尚未认定|未出责任认定书|(?:还没|尚未|没有|暂未)(?:定责|划分责任|出认定书)", q,
        )
        if liability and not re.search(r"(?:认为|觉得|主张|希望|是否|坚持|拒绝|不认可|要求).{0,5}$", q[:liability.start()]):
            facts["liability"] = liability[0]
        injury = re.search(
            r"无人受伤|没有人?受伤|没人受?伤|无人员伤亡|没有人员伤亡|仅财产损失|只有车损"
            r"|(?:我|对方|司机|乘客|行人|有人|人员)(?:也|都|腿|手|头部)?(?:受伤|伤残|住院|骨折)"
            r"|(?:受伤|骨折|住院)(?:了|在治疗)|(?:手腕|脚踝|膝盖|头部|[手腿脚腰肩背臂])(?:受伤|骨折|擦伤|扭伤)", q,
        )
        if injury and not re.search(r"(?:是否|不清楚|不确定|有没).{0,4}$", q[:injury.start()]):
            facts["injury"] = injury[0]

    for slot in (get_scene(scene_id) or {}).get("slots", []):
        for label in slot.get("options", []):
            if label and q == label:
                facts[slot["key"]] = label
    return facts


def separate_issue(scene_id: str, message: str, filled: dict) -> bool:
    if not re.search(r"[？?]|怎么办|如何处理|怎么处理|怎么维权", message):
        return False
    if re.search(r"^(那|这笔|本案|补充|更正|接着|如果|还有|上述)|记错|说错|同一家", message):
        return False
    facts = extract_known_slots(scene_id, message)
    if filled.get("claim") == wage_gap.CLAIM and facts.get("pay_request"):
        return False
    return any(filled.get(k) and facts.get(k) and facts[k] != filled[k]
               for k in ("claim", "dispute", "issue", "contract_type", "act_type"))


def update_slots(scene_id: str, message: str, filled: dict, waiting: bool) -> dict:
    if waiting and re.fullmatch(r"(?:选(?:项)?\s*)?[A-Da-d](?:[.、．:：\s]+.*)?", message.strip()):
        # 合并选项如“对方全责或主责”不能被事实识别截断成“对方全责”。
        return try_fill_from_message(scene_id, message, filled)
    facts = extract_known_slots(scene_id, message)
    if scene_id == "劳动用工" and filled.get("claim") == wage_gap.CLAIM:
        pay = wage_gap.extract(message)
        if pay.get("pay_request") and not pay.get("claim"):
            facts.pop("claim", None)
        facts.update(pay)
        if waiting and not facts and not re.search(r"怎么办|怎么做|直接分析|[？?]", message):
            facts["pay_reason"] = message.strip()[:160]
    if (scene_id == "劳动用工" and waiting and filled.get("claim") == "社保缴费"
            and facts.get("claim", "社保缴费") == "社保缴费"):
        if not facts.get("insurance_record") and re.search(r"查|记录|断缴|断交|扣款|基数|金额|险种|没交|已交|不清楚|不知道", message):
            facts["insurance_record"] = message.strip()[:160]
    if waiting and not facts and not re.search(r"[？?]|怎么办|帮我|怎么做|直接分析", message):
        # 仅在已追问且没有可独立识别的事实时，才按当前问题解释选项或自由补充。
        from app.services.fact_finding import reports_record, missing_records
        remaining = missing_slots(scene_id, filled)
        if (remaining and remaining[0]["key"] not in {"proof", "evidence"}
                and (reports_record(message) or missing_records(message))):
            return filled
        return try_fill_from_message(scene_id, message, filled)
    return {**filled, **facts}


def get_scene(scene_id: str) -> dict | None:
    for s in load_scenes():
        if s["id"] == scene_id:
            return s
    return None


def _parse_slots(raw: Any) -> dict:
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            return json.loads(raw) or {}
        except json.JSONDecodeError:
            return {}
    return {}


def get_session_slots(session_id: str) -> dict:
    row = db.query_one("SELECT scene, slots_json FROM session_slots WHERE session_id = ?", (session_id,))
    if not row:
        return {"scene": "", "slots": {}}
    return {"scene": row.get("scene") or "", "slots": _parse_slots(row.get("slots_json"))}


def save_session_slots(session_id: str, scene: str, slots: dict) -> None:
    existing = db.query_one("SELECT session_id FROM session_slots WHERE session_id = ?", (session_id,))
    payload = json.dumps(slots, ensure_ascii=False)
    if existing:
        db.execute(
            "UPDATE session_slots SET scene = ?, slots_json = ? WHERE session_id = ?",
            (scene, payload, session_id),
        )
    else:
        db.execute(
            "INSERT INTO session_slots (session_id, scene, slots_json) VALUES (?, ?, ?)",
            (session_id, scene, payload),
        )


def missing_slots(scene_id: str, filled: dict) -> list[dict]:
    scene = get_scene(scene_id)
    if not scene:
        return []
    if scene_id == "劳动用工" and filled.get("claim") == wage_gap.CLAIM:
        return [] if filled.get("pay_reason") else [wage_gap.question(filled)]
    if scene_id == "劳动用工" and filled.get("claim") == "社保缴费":
        return [] if filled.get("insurance_record") else [_INSURANCE_RECORD]
    if scene_id == "劳动用工" and filled.get("claim") == "个人参保":
        return []
    if scene_id == "婚姻家事" and filled.get("issue") in {"赡养", "继承", "遗产", "家暴", "离婚", "感情破裂"}:
        return []
    miss = []
    for slot in scene.get("slots") or []:
        key = slot["key"]
        if scene_id == "消费维权" and key == "product" and filled.get("demand") == "换货":
            continue
        if key == "hire_date" and filled.get("claim") in {"拖欠工资 / 加班费", "补齐少发或未发的工资", "工伤问题", "主动离职"}:
            continue
        if key == "children" and filled.get("issue") in {"彩礼", "分割财产", "财产分割", "财产分割 / 彩礼"}:
            continue
        if key == "dispute" and filled.get("deposit") in {"房东拒退押金", "押金被部分扣除"}:
            continue
        if key == "deposit" and filled.get("dispute") in {
            "提前解约 / 违约金", "房屋质量或维修", "租期或续租", "拖欠租金"
        }:
            continue
        val = (filled.get(key) or "").strip() if isinstance(filled.get(key), str) else filled.get(key)
        if slot.get("required", True) and not val:
            miss.append(slot)
    return miss


def build_slot_options(slot: dict) -> list[dict]:
    """返回 A/B/C（来自配置）+ 固定 D=其他情况。"""
    raw = list(slot.get("options") or [])
    out: list[dict] = []
    for i, label in enumerate(raw[:3]):
        text = str(label).strip()
        if not text:
            continue
        out.append({"key": _OPTION_KEYS[i], "label": text})
    # 不足 3 个时用占位，保证至少有可选
    while len(out) < 3:
        fallback = ["是", "否", "不确定"][len(out)]
        out.append({"key": _OPTION_KEYS[len(out)], "label": fallback})
    out.append({"key": "D", "label": _OTHER_LABEL})
    return out


def _resolve_choice(message: str, slot: dict) -> str | None:
    """把用户回复解析为槽位取值；无法识别时返回 None（整句填入）。"""
    text = (message or "").strip()
    if not text:
        return None
    options = build_slot_options(slot)

    # A. / A、 / 选A / 选项A
    m = re.match(r"^(?:选(?:项)?|选项)?\s*([A-Da-d])(?:[.、．:：\s]+)(.*)$", text)
    if m:
        key = m.group(1).upper()
        rest = (m.group(2) or "").strip()
        if key == "D":
            return rest if rest and rest != _OTHER_LABEL else None
        for opt in options:
            if opt["key"] == key:
                return rest if rest else opt["label"]
        return rest or None

    if re.fullmatch(r"[A-Da-d]", text):
        key = text.upper()
        if key == "D":
            return None
        for opt in options:
            if opt["key"] == key:
                return opt["label"]

    for opt in options:
        if opt["key"] == "D":
            continue
        if text == opt["label"] or opt["label"] in text:
            return opt["label"]

    if text in (_OTHER_LABEL, "其他", "别的情况"):
        return None

    return text


def try_fill_from_message(scene_id: str, message: str, filled: dict) -> dict:
    """启发式：把用户本轮回复填入第一个缺失槽位（支持 ABCD）。"""
    scene = get_scene(scene_id)
    if not scene:
        return filled
    out = dict(filled)
    for slot in missing_slots(scene_id, filled):
        key = slot["key"]
        if not out.get(key):
            resolved = _resolve_choice(message, slot)
            if resolved:
                out[key] = resolved
            else:
                # D 或其他自由描述：整句写入
                out[key] = message.strip()
            break
    return out


def build_slot_question(scene_id: str, missing: list[dict]) -> str:
    """气泡里只写问题；ABCD 由前端选项条展示，避免再让用户打字。"""
    if not missing:
        return ""
    first = missing[0]
    return f"**{first['prompt']}**"


def slots_context_text(scene_id: str, filled: dict) -> str:
    if not scene_id:
        return ""
    lines = [f"已识别场景：{scene_id}"]
    for k, v in filled.items():
        if v and not k.startswith("_"):
            lines.append(f"- {k}: {v}")
    return "\n".join(lines)


def need_slots_payload(missing: list[dict]) -> list[dict]:
    return [
        {
            "key": m["key"],
            "prompt": m["prompt"],
            "options": build_slot_options(m),
        }
        for m in missing
    ]
