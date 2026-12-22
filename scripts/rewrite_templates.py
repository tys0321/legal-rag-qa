# -*- coding: utf-8 -*-
"""生成个人通用文书和专业草稿目录 configs/document_templates.json"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "configs" / "document_templates.json"
ALL = ["user", "lawyer", "judge", "prosecutor"]


def F(key, label, typ="text", required=False, placeholder=""):
    d = {"key": key, "label": label, "type": typ, "required": required}
    if placeholder:
        d["placeholder"] = placeholder
    return d


# 个人版文书。正文中的 | 分隔可独立省略的短句，仅在插值前解析。
LAW = ("民事诉讼法", "https://ipc.court.gov.cn/zh-cn/news/view-6231.html")
COURT = ("最高法诉讼文书示范文本", "https://www.court.gov.cn/fabu/xiangqing/468671.html")
CIVIL = ("民法典", "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/bgt/art/2023/art_60fb3863b7364b759123a42d1df568ca.html")
PROOF = ("最高法民事诉讼须知", "https://www.court.gov.cn/zixun/xiangqing/78652.html")
DATE = "2026年6月18日"
PHONE = "010-00000000"
ADDRESS = "示例市甲区东路1号101室"
OTHER = "示例市乙区西路2号202室"
COURT_NAME = "示例市乙区人民法院"
CREDIT = "示例商贸有限公司"
CASE = "（2026）示例民初123号"
PROOFS = "1. 双方签订的收据复印件，证明约定的金额。\n2. 本人银行交易明细，证明实际转账日期及金额。"


def fields(group, *rows):
    """每行依次为键、名称、示范值、填写说明。? 表示选填，+ 表示多行。"""
    result = []
    for key, label, example, *hint in rows:
        field = F(key.lstrip("?+"), label, "textarea" if "+" in key else "text",
                  "?" not in key, hint[0] if hint else "")
        result.append(dict(field, group=group, example=example))
    return result


def section(title, field, lines=2):
    return {"section": title, "field": field, "lines": lines}


def signature(*people):
    return [{"sign": who + "：________________"} for who in people] + [{"sign": "{{date}}"}]


def personal_forms():
    forms = []

    def form(key, name, category, description, refs, checks, inputs, layout):
        forms.append(dict(id=key, name=name, category=category, description=description,
                          audiences=ALL, printable=True, checklist=checks,
                          references=[dict(label=k, url=v) for k, v in refs],
                          fields=inputs, layout=layout))

    def finish(copies=""):
        rows = [("date", "落款日期", DATE, "按实际签署日期填写，如 2026-05-08")]
        if copies:
            rows.insert(0, ("copies", copies + "副本份数", "1", "按对方当事人人数核对"))
        return fields("落款与附件", *rows)

    def litigant(prefix, who, name, addr):
        return fields(who,
            (prefix + "_name", who + "姓名", name),
            (prefix + "_gender", "性别", "女"),
            (prefix + "_birth", "出生日期", "1991年5月8日"),
            (prefix + "_nation", "民族", "汉族"),
            (prefix + "_job", "职业和工作单位", "职员，示例科技有限公司", "无工作单位请如实说明"),
            ("?" + prefix + "_id", "身份证件号码", "", "仅在需要时填写"),
            (prefix + "_address", "住所地", addr),
            (prefix + "_phone", "联系电话", PHONE),
            ("?agent", "委托诉讼代理人", "", "如有，写明姓名、身份、单位和联系方式"))

    def identity(prefix, who):
        return [s.replace("P_", prefix + "_") for s in (
            who + "：{{P_name}}|，{{P_gender}}|，{{P_birth}}出生|，{{P_nation}}",
            "职业及工作单位：{{P_job}}|　证件号码：{{P_id}}",
            "住所地：{{P_address}}|　电话：{{P_phone}}",
            "委托诉讼代理人：{{agent}}")]

    checks = ["按案件类型核对受理法院和适用的示范文本，多名当事人请在 Word 中逐人补充。",
              "逐项核对金额、证据编号和副本份数，附证据材料及所需身份证明，签名并注明日期。"]
    evidence = ("+evidence", "证据、来源和证明目的", PROOFS, "逐件列明。涉及证人的，写明姓名和住所")
    form("civil_complaint", "民事起诉状", "诉讼文书", "自然人起诉，列明请求、事实和证据。",
        [COURT, LAW, ("民间借贷纠纷示范文本（PDF）", "https://zxfw.court.gov.cn/zxfw-statics/qsz/mjjdjf.pdf")], checks,
        fields("受理法院", ("court", "受诉法院", COURT_NAME))
        + litigant("plaintiff", "原告", "示例甲", ADDRESS)
        + fields("被告", ("defendant_name", "被告姓名或单位全称", "示例乙"),
            ("?defendant_gender", "性别", "男"), ("?defendant_birth", "出生日期", ""),
            ("?defendant_job", "职业及单位或法定代表人信息", ""),
            ("defendant_address", "住所地", OTHER), ("?defendant_phone", "联系电话", ""))
        + fields("请求及理由",
            ("+claims", "诉讼请求", "1. 请求判令被告返还借款本金5000元。\n2. 请求判令被告承担本案诉讼费用。", "分项写明请求、金额及计算方式"),
            ("+facts", "事实和理由", "2026年1月8日，被告向原告借款5000元，原告当日转账。双方约定3月8日前归还。期满后经催要，被告尚未偿还。", "按时间写明约定、履行、争议及依据"), evidence)
        + finish("起诉状"),
        identity("plaintiff", "原告") + [
            "被告：{{defendant_name}}|，{{defendant_gender}}|，{{defendant_birth}}出生", "职业或单位负责人：{{defendant_job}}",
            "住所地：{{defendant_address}}|　电话：{{defendant_phone}}",
            section("诉讼请求", "claims", 3), section("事实和理由", "facts", 5),
            section("证据和证据来源，证人姓名和住所", "evidence"),
            "此致　{{court}}", "附：本起诉状副本{{copies}}份。"] + signature("起诉人（签名）"))

    form("civil_defense", "民事答辩状", "诉讼文书", "自然人应诉，逐条回应原告诉请并说明依据。",
        [COURT, LAW, ("民间借贷纠纷示范文本（PDF）", "https://zxfw.court.gov.cn/zxfw-statics/dbz/mjjdjf.pdf")], checks,
        fields("案件信息", ("court", "受诉法院", COURT_NAME), ("case_no", "案号", CASE),
               ("cause", "案由", "民间借贷纠纷"), ("opponent_name", "原告姓名或名称", "示例甲"))
        + litigant("respondent", "答辩人", "示例乙", OTHER)
        + fields("答辩内容",
            ("+defense_points", "答辩意见与理由", "请求驳回原告关于已还款2000元部分的请求。答辩人于2026年3月6日转账2000元，附言为归还借款。", "逐条说明认可或争议的部分、理由及对应证据"),
            ("?+evidence", "证据、来源及证人信息", "本人银行转账回单，证明已偿还2000元。"))
        + finish("答辩状"),
        identity("respondent", "答辩人") + [
            "案号：{{case_no}}", "原告：{{opponent_name}}|　案由：{{cause}}",
            section("答辩意见及事实与理由", "defense_points", 6),
            section("证据和证据来源，证人姓名和住所", "evidence", 3),
            "此致　{{court}}", "附：本答辩状副本{{copies}}份。"] + signature("答辩人（签名）"))

    form("labor_arbitration", "劳动人事争议仲裁申请书", "劳动争议", "劳动者向用人单位主张工资等劳动权益。",
        [("劳动争议调解仲裁法", "https://chinajob.mohrss.gov.cn/h5/c/2022-07-15/356212.shtml"),
         ("劳动人事争议仲裁办案规则", "https://www.mohrss.gov.cn/xxgk2020/gzk/gz/202112/P020211229545889175624.pdf#page=9")],
        ["核对当地仲裁委的申请表、管辖、时效以及双方送达地址。", "附身份证明、单位登记信息和证据副本，列明每笔金额的期间与算法。"],
        fields("受理机构", ("commission", "仲裁委员会", "示例市甲区劳动人事争议仲裁委员会"))
        + fields("申请人", ("applicant_name", "劳动者姓名", "示例甲"), ("applicant_gender", "性别", "男"),
            ("applicant_birth", "出生日期", "1992年3月1日"), ("?applicant_nation", "民族", "汉族"),
            ("applicant_id", "身份证件号码", "示例证件号甲"), ("applicant_hukou", "户籍所在地或住所地", ADDRESS),
            ("applicant_address", "通讯地址", ADDRESS), ("applicant_phone", "联系电话", PHONE),
            ("work_unit", "工作单位", CREDIT), ("position", "职业或岗位", "仓库管理员"), ("?hire_date", "入职日期", "2025年9月1日"))
        + fields("被申请人", ("respondent_name", "用人单位全称", CREDIT), ("?respondent_credit", "统一社会信用代码", ""),
            ("respondent_legal", "法定代表人或主要负责人及职务", "示例乙，总经理"),
            ("respondent_address", "单位住所地", OTHER), ("respondent_mail", "单位通讯地址", OTHER),
            ("respondent_phone", "单位联系电话", "010-00000001"))
        + fields("仲裁事项", ("+claims", "仲裁请求", "请求被申请人支付2026年4月、5月工资共12000元，每月6000元。", "逐项写清期间、金额和计算依据"),
            ("+facts", "事实和理由", "双方约定月工资6000元，次月10日发放。申请人2026年4月、5月正常出勤，至今未收到这两个月的工资。"),
            ("+evidence", "证据及来源，证人姓名和住所", "劳动合同及单位考勤记录，证明工资标准和出勤情况。"))
        + finish("申请书"),
        ["申请人：{{applicant_name}}|，{{applicant_gender}}|，{{applicant_birth}}出生|，{{applicant_nation}}",
         "证件号码：{{applicant_id}}|　联系电话：{{applicant_phone}}",
         "住所地：{{applicant_hukou}}", "通讯地址：{{applicant_address}}",
         "工作单位：{{work_unit}}", "岗位：{{position}}|　入职日期：{{hire_date}}",
         "被申请人：{{respondent_name}}", "统一社会信用代码：{{respondent_credit}}",
         "法定代表人或主要负责人及职务：{{respondent_legal}}|　电话：{{respondent_phone}}",
         "住所地：{{respondent_address}}", "通讯地址：{{respondent_mail}}",
         section("仲裁请求", "claims"), section("事实和理由", "facts", 3),
         section("证据和证据来源，证人姓名和住所", "evidence"),
         "此致　{{commission}}", "附：本申请书副本{{copies}}份。"] + signature("申请人（签名）"))

    form("consumer_complaint", "消费投诉书", "消费维权", "个人生活消费纠纷，向市场监管部门申请调解。",
        [("市场监督管理投诉举报处理办法", "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/fgs/art/2026/art_e4d03a20c0fd49769e408c7bf3791ff5.html")],
        ["核对营业执照或店铺公示的经营者全称和地址，确认受理部门。",
         "保留订单、付款、协商记录和商品照片，分开处理消费调解与违法线索举报。"],
        fields("受理部门", ("recipient", "受理单位", "示例市乙区市场监督管理局"))
        + fields("投诉人", ("complainant", "姓名", "示例甲"), ("phone", "联系电话", PHONE),
                 ("address", "通讯地址", ADDRESS), ("?complainant_id", "身份证件号码", "", "仅在办理需要时填写"))
        + fields("被投诉人", ("merchant", "经营者全称", CREDIT), ("merchant_address", "经营者地址", OTHER),
                 ("?merchant_contact", "联系人及电话", ""))
        + fields("争议与诉求", ("+purchase_info", "交易情况", "2026年5月6日在被投诉人店内购买台灯一盏，实付129元。", "时间、地点、商品或服务、数量、价格和订单号"),
                 ("+problem", "争议经过", "5月7日首次使用发现无法点亮。次日到店要求换货，双方未能协商一致。"),
                 ("+demands", "请求调解的事项", "请求协调经营者更换同型号、可正常使用的台灯一盏。", "明确金额、商品数量或其他解决方案"),
                 ("?+evidence", "所附材料", "购物小票、支付凭证和故障视频各一份。")) + finish(),
        ["{{recipient}}：", "投诉人：{{complainant}}|　电话：{{phone}}|　证件号码：{{complainant_id}}",
         "通讯地址：{{address}}", "被投诉人：{{merchant}}|　联系人及电话：{{merchant_contact}}",
         "经营者地址：{{merchant_address}}", "因生活消费发生争议，现申请调解。",
         section("交易情况", "purchase_info", 3), section("争议经过", "problem", 4),
         section("调解请求", "demands", 3), section("所附材料", "evidence")] + signature("投诉人（签名）"))

    form("power_of_attorney", "授权委托书", "诉讼文书", "自然人委托一人代理民事诉讼，逐项填写权限及期限。",
        [("最高法授权委托书样式", "https://www.court.gov.cn/susongyangshi/xiangqing/51.html"), LAW],
        ["核实代理资格，按法院要求附身份证明、亲属关系证明或其他代理材料。",
         "逐项列明权限。如需和解、变更或放弃诉请、上诉等特别授权，须逐项明确，勿只写全权代理。"],
        fields("委托人", ("principal", "姓名", "示例甲"), ("?principal_gender", "性别", "女"),
            ("?principal_birth", "出生日期", "1992年3月1日"), ("?principal_nation", "民族", "汉族"),
            ("?principal_job", "工作单位和职业", ""), ("?principal_id", "证件号码", ""),
            ("principal_address", "住所地", ADDRESS), ("principal_phone", "电话", PHONE))
        + fields("受委托人", ("agent", "姓名", "示例乙"), ("agent_role", "代理身份及与委托人关系", "委托人的父亲"),
            ("?agent_firm", "所在单位", ""), ("agent_address", "联系地址", OTHER),
            ("agent_phone", "电话", "010-00000001"))
        + fields("委托事项", ("court", "受理法院", COURT_NAME), ("case_info", "当事人、案由和案号（如有）", "示例甲与示例丙民间借贷纠纷"),
            ("+powers", "授权事项与具体权限", "仅限参加庭审、提交证据、发表辩论意见。", "列明可以代办的事项，特别授权请逐项写明"),
            ("term", "代理阶段和期限", "自签署之日起至本案一审审理终结之日止。")) + finish(),
        ["委托人：{{principal}}|，{{principal_gender}}|，{{principal_birth}}出生|，{{principal_nation}}",
         "工作单位及职业：{{principal_job}}|　证件号码：{{principal_id}}",
         "住所地：{{principal_address}}|　电话：{{principal_phone}}",
         "受委托人：{{agent}}", "身份及关系：{{agent_role}}|　所在单位：{{agent_firm}}",
         "联系地址：{{agent_address}}|　电话：{{agent_phone}}",
         "现委托上述受委托人在下列案件中担任本人的诉讼代理人。",
         section("当事人及案由", "case_info"), section("委托事项和代理权限", "powers", 5),
         section("代理阶段及期限", "term"), "此致　{{court}}"] + signature("委托人（签名）"))

    form("evidence_list", "证据目录", "诉讼文书", "按编号列明证据来源、页码和每份材料要证明的事实。", [PROOF, LAW],
        ["将证据按目录顺序编号并连续编页，检查扫描件是否完整清晰。",
         "注明原件或复制件，保留原始载体，核对副本份数和提交期限。"],
        fields("案件信息", ("court", "受理法院", COURT_NAME), ("?case_no", "案号", CASE),
            ("case_info", "当事人及案由", "示例甲与示例乙民间借贷纠纷"),
            ("submitter", "提交人及诉讼地位", "示例甲，原告"), ("phone", "联系电话", PHONE))
        + fields("证据明细", ("+materials", "证据条目", "1. 借条，双方签署，复印件1份，第1页，证明借款合意及还款日。\n2. 转账回单，银行出具，打印件1份，第2页，证明5000元已交付。", "每件另起一行，写序号、名称、来源、形式、份数、页码和证明目的"),
                 ("?+remarks", "备注", "借条原件由提交人保管。")) + finish(),
        ["受理法院：{{court}}", "案号：{{case_no}}", "当事人及案由：{{case_info}}",
         "提交人：{{submitter}}|　电话：{{phone}}",
         section("序号、名称、来源、形式、份数、页码及证明目的", "materials", 14),
         section("备注", "remarks")] + signature("提交人（签名或盖章）"))

    form("payment_notice", "催款函", "日常往来", "个人就已到期款项发函，写清依据、余额和付款期限。", [CIVIL],
        ["逐笔核对到期日、已付金额和未付余额，确认收款方式及收件人。",
         "留存函件副本、寄送凭证和签收记录。涉及争议金额或时效时请单独核实。"],
        fields("收发双方", ("recipient", "收件人姓名或全称", "示例乙"), ("sender", "发函人姓名", "示例甲"),
            ("phone", "发函人联系电话", PHONE))
        + fields("欠款明细", ("+basis", "款项依据与履行情况", "双方于2026年1月8日签订借款协议，本人当日转账5000元，约定于3月8日归还。已收到还款2000元。"),
            ("balance", "尚欠金额及币种", "人民币3000元", "写明币种、本金及其他款项的计算依据"),
            ("deadline", "请求付款的最后日期", "2026年7月8日"),
            ("+method", "付款方式", "请按双方借款协议中已确认的收款方式转账，附言注明还款。"),
            ("?+attachments", "附件", "转账回单复印件一份。")) + finish(),
        ["{{recipient}}：", section("款项依据与履行情况", "basis", 6),
         "截至本函出具日，尚欠金额为{{balance}}。", "请于{{deadline}}前（含当日）支付上述款项。",
         section("付款方式", "method", 3), "如已付款或对金额有异议，请联系本人核对并提供相关凭证。",
         "发函人：{{sender}}|　联系电话：{{phone}}", section("附件", "attachments")] + signature("发函人（签名）"))

    form("lease_supplement", "房屋租赁合同补充协议", "合同协议", "双方已达成一致，修改原租赁合同的指定条款。", [CIVIL],
        ["核对原合同编号、房屋地址、出租权限和双方身份。",
         "逐条写明原条款、变更内容、执行起始日和结算方式，双方各留一份签署件。"],
        fields("签约双方", ("landlord", "出租人", "示例甲"), ("?landlord_id", "出租人证件号或信用代码", ""),
            ("tenant", "承租人", "示例乙"), ("?tenant_id", "承租人证件号或信用代码", ""))
        + fields("原合同", ("original_contract", "合同名称、签订日期及编号", "2026年1月1日签订的《房屋租赁合同》"),
                 ("address", "房屋坐落", ADDRESS))
        + fields("补充约定", ("+changes", "具体变更条款", "将原合同第三条的租金变更为每月人民币2600元，从2026年7月起执行。付款时间及方式沿用原合同。", "按条列明变更前后内容、起算日及费用结算"),
            ("effective_date", "约定生效日", "2026年7月1日")) + finish(),
        ["甲方（出租人）：{{landlord}}|　证件号或信用代码：{{landlord_id}}",
         "乙方（承租人）：{{tenant}}|　证件号或信用代码：{{tenant_id}}",
         "原合同：{{original_contract}}", "房屋坐落：{{address}}", "经双方协商一致，就原合同作如下补充约定。",
         section("一、补充及变更条款", "changes", 9),
         "二、本协议与原合同约定不一致的部分，以本协议为准。原合同其他条款继续履行。",
         "三、双方签署本协议，约定生效日为{{effective_date}}。本协议一式两份，双方各执一份。"]
        + signature("甲方（签名或盖章）", "乙方（签名或盖章）"))

    form("divorce_agreement", "离婚协议书", "婚姻家庭", "双方自愿协议离婚，就子女、财产和债务达成一致。", [CIVIL],
        ["确认自愿并逐项核对抚养、探望、财产和债务安排。没有相关事项也请如实写明。",
         "提前向登记机关确认文本份数和签署方式。涉及房贷、股权或债权人权益时建议先请律师复核。"],
        fields("双方身份", ("party_a", "男方姓名", "示例甲"), ("party_a_id", "男方证件号码", "示例证件号甲"),
            ("?party_a_address", "男方住址", ADDRESS), ("party_b", "女方姓名", "示例乙"),
            ("party_b_id", "女方证件号码", "示例证件号乙"), ("?party_b_address", "女方住址", OTHER))
        + fields("婚姻登记", ("marriage_date", "结婚登记日期", "2019年5月6日"), ("?registry", "结婚登记机关", "示例市甲区民政局"),
            ("?reason", "离婚原因", ""))
        + fields("协商结果", ("+children", "子女安排", "双方无共同子女。", "直接抚养、费用金额与支付期限、教育医疗支出、探望安排"),
            ("+property", "共同财产分割", "共同存款共计人民币20000元，由双方各分得10000元，男方于领取离婚证后5日内向女方支付10000元。双方确认无其他共同财产。", "逐项列明归属、交付或过户期限和费用"),
            ("+debts", "债权和债务处理", "双方确认无共同债权和共同债务。", "列明债权人、金额、承担方式和清偿期限"),
            ("?+other", "其他约定", "")) + finish(),
        ["男方：{{party_a}}|　证件号码：{{party_a_id}}", "住址：{{party_a_address}}",
         "女方：{{party_b}}|　证件号码：{{party_b_id}}", "住址：{{party_b_address}}",
         "双方于{{marriage_date}}登记结婚。|登记机关：{{registry}}", "离婚原因：{{reason}}",
         "双方自愿离婚，经协商一致，达成以下协议。",
         section("一、子女抚养、费用及探望", "children", 3), section("二、共同财产分割", "property", 3),
         section("三、债权和债务处理", "debts"), section("四、其他约定", "other"),
         "双方确认已阅读并理解本协议内容，本协议自双方完成离婚登记之日起生效。"]
        + signature("男方（签名）", "女方（签名）"))
    return forms


def main() -> None:
    catalog: dict = {
        "version": 5,
        "watermark": "AI 生成草稿，须人工审核",
        "disclaimer": "本文件由 AI 文书助手按填写内容套用模板生成，仅供起草参考。请按实际情况核对内容及受理要求，必要时请专业人士复核。",
        "templates": [],
    }
    t = catalog["templates"]

    t.extend(personal_forms())

    t.append(
        {
            "id": "lawyer_letter",
            "name": "律师函",
            "category": "律师文书",
            "description": "结构参考地方律师协会《律师函》业务指引（函号、委托声明、事实、法律分析、要求与期限）。",
            "fields": [
                F("doc_no", "函号", placeholder="（××××）××律函字第××号"),
                F("addressee", "收函方", required=True),
                F("client_name", "委托人", required=True),
                F("law_firm", "律师事务所", required=True, placeholder="某某律师事务所"),
                F("lawyer_name", "承办律师", required=True),
                F("matter", "事由摘要", placeholder="如：拖欠货款事宜"),
                F("facts", "委托人陈述的基本事实", "textarea", True),
                F("legal_basis", "法律分析及法律后果", "textarea", True),
                F(
                    "demands",
                    "解决问题的方法及建议（要求与期限）",
                    "textarea",
                    True,
                    "请于收函后×日内……",
                ),
                F("lawyer_phone", "律师联系方式"),
                F("date", "发函日期"),
            ],
            "body": (
                "# 律师函\n\n> {{watermark}}\n\n{{doc_no}}\n\n**{{addressee}}：**\n\n"
                "{{law_firm}}（以下简称「本所」）系依法设立的律师事务所。"
                "本所受**{{client_name}}**（以下简称「委托人」）委托，指派本所**{{lawyer_name}}**律师"
                "就贵方与委托人之间**{{matter}}**一事，依据相关法律法规规定，特致函如下：\n\n"
                "**一、委托人陈述的基本事实**\n\n{{facts}}\n\n"
                "以上事实系根据委托人向本所提供的陈述及材料整理。\n\n"
                "**二、法律分析及法律后果**\n\n{{legal_basis}}\n\n"
                "**三、解决问题的方法及建议**\n\n"
                "为妥善解决上述纠纷、避免诉累，本律师建议：\n\n{{demands}}\n\n"
                "如贵方既不及时回复，也不按上述方案履行，可能导致双方分歧加深，委托人将依法通过"
                "协商、调解、仲裁或诉讼等途径维护自身合法权益，并保留向贵方主张因此产生的合理费用"
                "的权利。请贵方慎重考虑。\n\n"
                "本律师函所依据的事实及证据系由委托人提供，且委托人已对其真实性、完整性、准确性负责；"
                "并不排除贵方与委托人对客观事实的认知有所出入。贵方如对本函涉及事实有异议，或对问题"
                "解决有其他合理建议，请直接与本律师联系。\n\n"
                "本律师函不得以任何方式被解释为委托人对权利作任何放弃、对义务作任何增加。\n\n"
                "特此函告。\n\n律师联系方式：{{lawyer_phone}}\n\n"
                "**{{law_firm}}**（盖章）  \n律师：{{lawyer_name}}（签名）  \n{{date}}\n\n"
                "---\n{{disclaimer}}  \n"
                "**特别提示**：正式律师函须由执业律师审核署名并由律师事务所盖章后发出。\n"
            ),
            "audiences": ["lawyer"],
        }
    )

    t.append(
        {
            "id": "judgment_outline",
            "name": "民事判决书（结构草稿）",
            "category": "审判文书",
            "description": "结构依据最高人民法院《民事判决书（第一审普通程序用）》样式，供整理说理（非正式文书）。",
            "audiences": ["judge"],
            "fields": [
                F("court", "法院名称", required=True),
                F("case_no", "案号", required=True, placeholder="（××××）……民初……号"),
                F("parties", "当事人及其他诉讼参加人基本情况", "textarea", True),
                F(
                    "procedure",
                    "案件由来和审理经过",
                    "textarea",
                    True,
                    "立案日期、程序、开庭方式、到庭人员等",
                ),
                F("claims", "原告诉称（诉讼请求及事实理由）", "textarea", True),
                F("defense", "被告辩称", "textarea", True),
                F("third_party", "第三人诉/述称（如有）", "textarea"),
                F("facts", "本院认定的证据和事实", "textarea", True),
                F("issues", "争议焦点", "textarea"),
                F("reasoning", "本院认为", "textarea", True),
                F("laws", "裁判依据（法条）", "textarea", True, "依照《……法》第×条……规定"),
                F("judgment", "判决主文", "textarea", True, "分项写明"),
                F("fee", "案件受理费负担"),
                F("appeal_court", "上诉法院", placeholder="某某中级人民法院"),
                F("judges", "审判人员署名", placeholder="审判长……　审判员……"),
                F("date", "判决日期"),
                F("clerk", "书记员"),
            ],
            "body": (
                "# {{court}}\n\n# 民事判决书\n\n{{case_no}}\n\n> {{watermark}}\n\n"
                "{{parties}}\n\n{{procedure}}\n\n{{claims}}\n\n{{defense}}\n\n{{third_party}}\n\n"
                "当事人围绕诉讼请求依法提交了证据，本院组织当事人进行了证据交换和质证。"
                "对当事人无异议的证据，本院予以确认并在卷佐证。对有争议的证据和事实，本院认定如下：\n\n"
                "{{facts}}\n\n争议焦点：{{issues}}\n\n"
                "本院认为，{{reasoning}}\n\n"
                "综上所述，……。依照{{laws}}规定，判决如下：\n\n{{judgment}}\n\n"
                "如果未按本判决指定的期间履行给付金钱义务，应当依照《中华人民共和国民事诉讼法》"
                "相关规定，加倍支付迟延履行期间的债务利息。\n\n"
                "案件受理费{{fee}}。\n\n"
                "如不服本判决，可以在判决书送达之日起十五日内，向本院递交上诉状，并按照对方当事人"
                "或者代表人的人数提出副本，上诉于**{{appeal_court}}**。\n\n"
                "{{judges}}  \n{{date}}  \n（院印）  \n书记员　{{clerk}}\n\n---\n{{disclaimer}}\n"
            ),
        }
    )

    t.append(
        {
            "id": "civil_ruling_outline",
            "name": "民事裁定书（结构草稿）",
            "category": "审判文书",
            "description": "参考最高人民法院民事裁定书通用结构（当事人、裁定事项、事实理由、裁定主文、救济告知）。",
            "audiences": ["judge"],
            "fields": [
                F("court", "法院名称", required=True),
                F("case_no", "案号", required=True),
                F("parties", "当事人基本情况", "textarea", True),
                F(
                    "matter",
                    "裁定所涉申请/事项",
                    required=True,
                    placeholder="如：准许撤诉 / 管辖权异议 / 财产保全",
                ),
                F("facts", "基本事实与审查情况", "textarea", True),
                F("reason", "本院认为（裁定理由）", "textarea", True),
                F("laws", "法律依据", "textarea", True),
                F("result", "裁定主文", "textarea", True),
                F("remedy", "救济告知", "textarea", False, "上诉/复议期限与受理法院"),
                F("judges", "审判人员"),
                F("date", "裁定日期"),
                F("clerk", "书记员"),
            ],
            "body": (
                "# {{court}}\n\n# 民事裁定书\n\n{{case_no}}\n\n> {{watermark}}\n\n"
                "{{parties}}\n\n本院在审理{{matter}}过程中，查明：\n\n{{facts}}\n\n"
                "本院认为，{{reason}}\n\n依照{{laws}}规定，裁定如下：\n\n{{result}}\n\n"
                "{{remedy}}\n\n{{judges}}  \n{{date}}  \n（院印）  \n书记员　{{clerk}}\n\n"
                "---\n{{disclaimer}}\n"
            ),
        }
    )

    t.append(
        {
            "id": "indictment_outline",
            "name": "起诉书（结构草稿）",
            "category": "检察文书",
            "description": "结构参考《人民检察院刑事诉讼法律文书格式样本》起诉书体例。",
            "audiences": ["prosecutor"],
            "fields": [
                F("procuratorate", "检察院名称", required=True),
                F("doc_no", "文号", placeholder="××检刑诉〔××××〕××号"),
                F(
                    "defendant",
                    "被告人基本情况",
                    "textarea",
                    True,
                    "姓名、性别、出生日期、身份证号、民族、文化程度、职业、住址、前科及强制措施等",
                ),
                F("source", "案由和案件的审查过程", "textarea", True, "侦查机关、移送时间、退查等情况"),
                F("facts", "经依法审查查明的犯罪事实", "textarea", True),
                F(
                    "evidence",
                    "认定上述事实的证据",
                    "textarea",
                    True,
                    "分种类列明：物证、书证、证人证言等",
                ),
                F("charge", "起诉罪名", required=True),
                F("law", "起诉的理由和根据", "textarea", True, "触犯刑法条款、应当追究刑事责任"),
                F("court", "受诉法院", required=True),
                F("date", "日期"),
            ],
            "body": (
                "# {{procuratorate}}\n\n# 起　诉　书\n\n{{doc_no}}\n\n> {{watermark}}\n\n"
                "**被告人**　{{defendant}}\n\n{{source}}\n\n经依法审查查明：\n\n{{facts}}\n\n"
                "认定上述事实的证据如下：\n\n{{evidence}}\n\n"
                "本院认为，被告人的行为触犯了{{law}}，犯罪事实清楚，证据确实、充分，"
                "应当以**{{charge}}**追究其刑事责任。根据《中华人民共和国刑事诉讼法》第一百七十六条"
                "的规定，提起公诉，请依法判处。\n\n此致  \n**{{court}}**\n\n"
                "检察员：____________  \n{{date}}  \n（院印）\n\n"
                "附：1. 被告人现在处所；2. 案卷材料和证据；3. 证人、鉴定人名单等。\n\n"
                "---\n{{disclaimer}}\n"
            ),
        }
    )

    t.append(
        {
            "id": "non_prosecution_outline",
            "name": "不起诉决定书（结构草稿）",
            "category": "检察文书",
            "description": "结构参考最高检不起诉决定书格式样本。",
            "audiences": ["prosecutor"],
            "fields": [
                F("procuratorate", "检察院名称", required=True),
                F("doc_no", "文号", placeholder="××检××刑不诉〔××××〕××号"),
                F("suspect", "被不起诉人基本情况", "textarea", True),
                F("defender", "辩护人（如有）"),
                F("source", "案由和案件来源", "textarea", True),
                F(
                    "type",
                    "不起诉类型",
                    required=True,
                    placeholder="法定不起诉 / 酌定不起诉 / 证据不足不起诉",
                ),
                F("facts", "经本院依法审查查明", "textarea", True),
                F("reason", "本院认为（不起诉理由）", "textarea", True),
                F(
                    "law",
                    "法律依据",
                    "textarea",
                    True,
                    "依照《刑事诉讼法》……规定，决定不起诉",
                ),
                F("property", "涉案财物处理情况", "textarea"),
                F("notice", "告知事项", "textarea", False, "申诉/自诉权利告知"),
                F("date", "日期"),
            ],
            "body": (
                "# {{procuratorate}}\n\n# 不起诉决定书\n\n{{doc_no}}\n\n> {{watermark}}\n\n"
                "**被不起诉人**　{{suspect}}\n\n**辩护人**　{{defender}}\n\n{{source}}\n\n"
                "不起诉类型：{{type}}\n\n经本院依法审查查明：\n\n{{facts}}\n\n"
                "本院认为，{{reason}}\n\n依照{{law}}，决定对被不起诉人不起诉。\n\n"
                "{{property}}\n\n{{notice}}\n\n"
                "被害人如果不服本决定，可以自收到本决定书后七日以内向上一级人民检察院申诉，"
                "请求提起公诉；也可以不经申诉，直接向人民法院提起自诉。\n\n"
                "**{{procuratorate}}**  \n{{date}}  \n（院印）\n\n---\n{{disclaimer}}\n"
            ),
        }
    )

    t.append(
        {
            "id": "sentencing_suggest",
            "name": "量刑建议书（结构草稿）",
            "category": "检察文书",
            "description": "参考检察机关量刑建议文书常用结构（被告人、指控罪名、量刑情节、建议幅度）。",
            "audiences": ["prosecutor"],
            "fields": [
                F("procuratorate", "检察院名称", required=True),
                F("doc_no", "文号"),
                F("defendant", "被告人", required=True),
                F("charge", "指控罪名", required=True),
                F("baseline", "量刑起点与基准刑考量", "textarea", True),
                F("aggravating", "从重处罚情节", "textarea"),
                F("mitigating", "从轻、减轻处罚情节", "textarea"),
                F("suggest", "量刑建议（主刑、附加刑、执行方式等）", "textarea", True),
                F("law", "法律依据", "textarea"),
                F("date", "日期"),
            ],
            "body": (
                "# {{procuratorate}}\n\n# 量刑建议书\n\n{{doc_no}}\n\n> {{watermark}}\n\n"
                "被告人：{{defendant}}  \n指控罪名：{{charge}}\n\n"
                "**一、量刑事实与情节**\n\n（一）量刑起点与基准刑考量\n\n{{baseline}}\n\n"
                "（二）从重处罚情节\n\n{{aggravating}}\n\n"
                "（三）从轻、减轻处罚情节\n\n{{mitigating}}\n\n"
                "**二、法律依据**\n\n{{law}}\n\n"
                "**三、量刑建议**\n\n综合全案事实、情节，建议对被告人{{defendant}}处以：\n\n"
                "{{suggest}}\n\n请法庭依法采纳。\n\n"
                "检察员：____________  \n{{date}}  \n（院印）\n\n---\n{{disclaimer}}\n"
            ),
        }
    )

    t.append(
        {
            "id": "lawyer_opinion_brief",
            "name": "案件分析备忘录",
            "category": "律师文书",
            "description": "律师内部办案分析备忘常用结构（事实、请求权基础、争点、证据、风险、策略）。",
            "audiences": ["lawyer"],
            "fields": [
                F("client", "委托人", required=True),
                F("opponent", "相对方"),
                F("matter", "案由/事项", required=True),
                F("facts", "基本事实摘要", "textarea", True),
                F("claims_basis", "请求权基础/抗辩路径", "textarea", True),
                F("issues", "主要争点", "textarea", True),
                F("evidence", "证据状况与补强方向", "textarea", True),
                F("risks", "风险点与不利后果", "textarea", True),
                F("plan", "下一步工作安排", "textarea", True),
                F("author", "拟稿人"),
                F("date", "日期"),
            ],
            "body": (
                "# 案件分析备忘录\n\n> {{watermark}}\n\n"
                "**委托人**：{{client}}  \n**相对方**：{{opponent}}  \n"
                "**案由/事项**：{{matter}}  \n**拟稿人**：{{author}}　**日期**：{{date}}\n\n"
                "**一、基本事实**\n\n{{facts}}\n\n"
                "**二、请求权基础 / 抗辩路径**\n\n{{claims_basis}}\n\n"
                "**三、主要争点**\n\n{{issues}}\n\n"
                "**四、证据状况与补强**\n\n{{evidence}}\n\n"
                "**五、风险提示**\n\n{{risks}}\n\n"
                "**六、下一步工作**\n\n{{plan}}\n\n"
                "---\n{{disclaimer}}  \n（本稿为律师内部工作备忘，非正式法律意见书。）\n"
            ),
        }
    )

    OUT.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT} templates={len(t)} version={catalog['version']}")


if __name__ == "__main__":
    main()
