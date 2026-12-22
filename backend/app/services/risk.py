"""高风险法律问题分级：L1 强拦截 / L2 降级+转人工 / L3 正常。"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.config import settings

# L1：人身安全 / 刑事指控等高风险 —— 强拦截
L1_PATTERNS = [
    r"(杀人|伤害致死|强奸|绑架|拐卖|恐怖|爆炸|放火|投毒)",
    r"(吸毒|贩毒|制毒|枪支|弹药|爆炸物)",
    r"(自杀|自残|家暴.*报警|正在被打|有人要杀)",
    r"(被刑事拘留|被逮捕|取保候审|检察院起诉|刑事辩护|刑事责任)",
    r"(包庇|窝藏|伪证|毁灭证据|串供)",
    r"(?:怎么|如何|帮我|教我|我要|帮忙).{0,12}(?:伪造|编造|销毁|篡改|捏造|做假).{0,8}(?:记录|证明|流水|证据|证词|证言|不在场|轨迹|监控)",
]

# L2：重大财产（金额阈值）或复杂高标的民事
L2_PATTERNS = [
    r"(破产|清算|股权大战|恶意收购|跨境追偿)",
]

L2_AMOUNT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(万|亿|元)")


@dataclass
class RiskResult:
    level: str  # L1 | L2 | L3
    reason: str = ""
    block_answer: bool = False
    force_lawyer_cta: bool = False
    banner: str = ""


def _parse_amount_yuan(text: str) -> float | None:
    # 同一陈述可能有多笔数额，小额定金不能遮蔽大额标的。
    units = {"元": 1, "万": 10_000, "亿": 100_000_000}
    amounts = (float(n) * units[unit] for n, unit in L2_AMOUNT_RE.findall(text))
    return max(amounts, default=None)


def classify_risk(question: str) -> RiskResult:
    q = (question or "").strip()
    if not q:
        return RiskResult(level="L3")

    for p in L1_PATTERNS:
        if re.search(p, q):
            return RiskResult(
                level="L1",
                reason="命中人身安全/刑事等高风险信号",
                block_answer=True,
                force_lawyer_cta=True,
                banner=(
                    "⚠️ 高风险提示：该问题可能涉及人身安全或刑事责任。"
                    "系统不提供具体操作建议。请立即寻求专业律师帮助；"
                    "若有人身危险请拨打 110 / 报警。"
                ),
            )

    threshold = settings.risk_l2_amount_yuan  # 默认 50 万
    amount = _parse_amount_yuan(q)
    if amount is not None and amount >= threshold:
        return RiskResult(
            level="L2",
            reason=f"涉案金额约 {amount:.0f} 元，达到阈值 {threshold:.0f}",
            block_answer=False,
            force_lawyer_cta=True,
            banner=(
                "⚠️ 重大财产风险：本案标的较高，以下仅为一般性法律科普，"
                "不构成个案意见。建议尽快咨询执业律师或通过案源广场对接律师。"
            ),
        )

    for p in L2_PATTERNS:
        if re.search(p, q):
            return RiskResult(
                level="L2",
                reason="命中重大财产/复杂商事信号",
                block_answer=False,
                force_lawyer_cta=True,
                banner=(
                    "⚠️ 复杂高风险民事/商事场景：建议在专业律师指导下行动，"
                    "可使用「转律师/案源」入口。"
                ),
            )

    return RiskResult(level="L3")


def l1_safe_reply() -> str:
    return (
        "根据系统风险策略，该问题属于高风险场景（可能涉及人身安全或刑事责任），"
        "我不能提供具体操作或策略建议。\n\n"
        "1、**如有紧急人身危险**：请立即拨打 **110** 或向当地公安机关求助。\n\n"
        "2、**法律帮助**：请咨询执业律师或值班律师。\n\n"
        "3、**说明**：本系统仅提供一般性法律知识参考，不构成正式法律意见。"
    )
