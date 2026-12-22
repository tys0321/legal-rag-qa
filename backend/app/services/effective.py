"""法规时效（效力状态）模块。

通过文本规则识别法规的效力信号。旧版 detect_status 的默认输出仅供兼容，
入库和展示时，对没有核验记录的默认状态标注“效力待核实”。
- 已废止/已失效：含「已废止」「同时废止」「失效」「不再适用」等标记；
- 已修订：含「修正」「修订」「修改决定」等，或标题带修正年份；
- 部分失效：含「部分条款失效」等。

核对选编与国家法律法规数据库的离线复核记录，保留原有失效与版本限制。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.services.citation_verify import article_label
from app.services import law_validity

# 废止/失效强信号
REPEALED_PATTERNS = [
    r"本(法|条例|办法|规定|细则).{0,20}(废止|失效|不再适用)",
    r"自.{0,20}起(同时)?废止",
    r"予以(废止|终止执行)",
    # 合同、决定等也可被撤销。须明确指向本规范，不能据此将整份法规排除。
    r"本(?:法|条例|办法|规定|细则|决定)(?:自[^，。；\n]{1,20}起)?(?:同时)?予以撤销",
    r"已经(被|为).{0,30}(取代|替代)",
    r"(现予|予以)废止",
]

# 修订信号
REVISED_PATTERNS = [
    r"(根据|依据).{0,20}(修改|修正).{0,20}(决定|意见)",
    r"(修正案|修订本|修改决定)",
    r"第.{0,10}次(修正|修订)",
]

# 部分失效（某条款/某章废止，而非全文）
PARTIAL_PATTERNS = [
    r"部分(条款|条文).{0,10}(失效|废止)",
    r"(第[一二三四五六七八九十百千0-9]+条)(、第[一二三四五六七八九十百千0-9]+条)*.{0,20}(废止|失效)",
    r"(第[一二三四五六七八九十百千0-9]+章).{0,20}(废止|失效)",
]

# 标题中的修正年份（如 2018年修正）
TITLE_REVISION_RE = re.compile(r"(19|20)\d{2}年(修正|修订)")

PENDING_STATUS = "效力待核实"
PENDING_DETAIL = "没有可核对的效力确认记录，请对照官方原文及事项发生时的适用版本。"
_INAPPLICABLE = re.compile(r"版本受限|废止|失效|未生效|未施行|即将施行|尚未实施|停止施行|停止执行|不再适用")


def normalize_hit(hit: dict) -> dict:
    """保留真实效力说明。旧索引中的默认值和未检出失效信号均不代表已核实。"""
    status = str(hit.get("effective_status") or "").strip()
    detail = str(hit.get("effective_detail") or "").strip()
    title = str(hit.get("title") or "")
    label = article_label(hit)
    review, reason = law_validity.lookup(title, label, str(hit.get("text") or ""), hit.get("category", ""))
    normalized = dict(hit)
    old_review = normalized.pop("effective_id", None)
    if detail.startswith(law_validity.DATABASE + " · "):
        detail = ""
    suffix = re.search(r"[（(【](已废止|已失效|部分失效|尚未生效|尚未施行)[）)】]", title)
    warning = law_validity.archive_warning(hit)
    if warning:
        status, detail = "版本受限", warning
    elif suffix:
        status, detail = suffix[1], "标题标有该效力状态。"
    elif _INAPPLICABLE.search(status):
        detail = detail or "本条目不可直接用作当前判断依据。"
    elif status in {"已修订", "已修正"} or TITLE_REVISION_RE.search(title):
        status = "已修订"
        if "适用版本" not in detail:
            detail = (detail + " 请核对修订内容及适用版本。").strip()
    elif review:
        status, detail = "现行有效", review.detail()
        normalized["effective_id"] = review.document_id
    elif (
        reason or old_review
        or status != "现行有效" or not detail or hit.get("match") == "lexical"
        or re.search(r"未检测到|未发现|未见|未核实|未经核实|未核验|未查到|待核实|未确认|自动推断|规则推断", detail)
        or not re.search(r"核验|核实|核对|校订|核查|复核|官方|发布原文|法规数据库|人工确认", detail)
    ):
        status = PENDING_STATUS
        detail = reason or PENDING_DETAIL
    normalized.update(effective_status=status, effective_detail=detail)
    if label:
        normalized["article"] = label
    return normalized


def answer_sources(hits: list[dict]) -> list[dict]:
    """历史版本可以检索，但不将效力明确受限的材料作为本轮分析依据。"""
    sources = (normalize_hit(hit) for hit in hits)
    return [s for s in sources if not _INAPPLICABLE.search(s["effective_status"]) and str(s.get("text") or "").strip()]


def refresh_sources(payload: dict) -> dict:
    """按当前记录重查历史引用，不改写历史结论、数据库内容或引用顺序。"""
    sources = payload.get("sources")
    if not isinstance(sources, list):
        return payload
    return {**payload, "sources": [
        normalize_hit(hit) if isinstance(hit, dict) and hit.get("title") else hit for hit in sources
    ]}


def status_for_index(title: str, text_head: str, body: str = "") -> EffectiveStatus:
    """新文档入库采用保守标签，保留规则检测到的具体证据。"""
    raw = detect_status(title, text_head, body)
    hit = normalize_hit({"title": title, "effective_status": raw.status, "effective_detail": raw.detail})
    return EffectiveStatus(hit["effective_status"], raw.evidence, hit["effective_detail"])


@dataclass
class EffectiveStatus:
    """法规效力状态。"""

    status: str = "现行有效"        # 现行有效 / 已废止 / 已修订 / 部分失效 / 未知
    evidence: list[str] = field(default_factory=list)  # 判断依据
    detail: str = ""


def detect_status(title: str, text_head: str, body: str = "") -> EffectiveStatus:
    """根据标题与正文开头推断效力状态。"""
    sample = (text_head + "\n" + body[:2000])
    evidence: list[str] = []

    # 1) 部分条款失效（优先于整体废止判断：如「第X条废止」≠ 全文废止）
    for pat in PARTIAL_PATTERNS:
        m = re.search(pat, sample)
        if m:
            return EffectiveStatus(status="部分失效", evidence=[m.group(0)], detail="检测到部分条款失效")
    # 2) 整体废止/失效（排除仅个别条款废止的情况）
    for pat in REPEALED_PATTERNS:
        m = re.search(pat, sample)
        if m:
            return EffectiveStatus(status="已废止", evidence=[m.group(0)], detail="检测到废止/失效表述")
    # 3) 修订
    for pat in REVISED_PATTERNS:
        m = re.search(pat, sample)
        if m:
            evidence.append(m.group(0))
    if TITLE_REVISION_RE.search(title):
        evidence.append(f"标题含修正年份: {TITLE_REVISION_RE.search(title).group(0)}")
    if evidence:
        return EffectiveStatus(status="已修订", evidence=evidence, detail="检测到修订/修正标记")
    return EffectiveStatus(status="现行有效", evidence=[], detail="未检测到失效或修订标记")
