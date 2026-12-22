"""RAG 问答核心：混合检索 → 重排 → 生成 → 引用验证 → 自批评 → 置信度。

回答规范：
- 回答必须基于检索材料，引用用 [1] [2] 标注，对应材料编号；
- 未检索到相关依据时，明确告知「未检索到相关依据」，绝不编造法条；
- 生成的引用必须能映射回检索结果，否则丢弃该引用标注。
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from app.core.config import settings
from app.schemas.chat import AnswerSectionOut, CaseOut, SourceOut
from app.repositories.vector_store import get_store
from app.services.article_selection import (
    CROSS_REFERENCE_NOTICE, SELECTION_PROMPT, ArticleSelection, can_select, clarification, follow_up_candidates,
    missing_document, render_selection,
)
from app.services.citation_verify import ARTICLE_REFERENCE_RE, requested_excerpts
from app.services.critic import confidence_label, self_critic
from app.services.effective import answer_sources
from app.services.evidence_plan import SYSTEM_PROMPT, EvidencePlan, PlanError, parse_plan, render_plan, validated_question
from app.services.llm import chat
from app.services.library_search import supplement
from app.services.reading_guides import guide_targets, match_guide, reading_sections, user_text
from app.services import reimbursement, wage_gap
from app.services.router import route_query

DISCLAIMER = "⚠️ 以上内容由 AI 基于知识库生成，仅供参考，不构成正式法律意见。具体案件请咨询专业法律人士。"

FAST_SYSTEM_PROMPT = """你是「中国法律知识问答助手」，回答用户的常识性法律问题或日常问候。

规则：
- 回答准确、简洁、友好，符合大众阅读习惯；
- 这是通识性回答，不引用具体法条；如需了解具体法条请提示用户咨询知识库；
- 涉及个人具体法律事务时，提醒用户内容仅供参考，建议咨询专业法律人士。
"""


@dataclass
class RagResult:
    answer: str
    mode: str = "slow"  # fast | slow | slot | risk_block
    sources: list[dict] = field(default_factory=list)
    disclaimer: str = DISCLAIMER
    routed_reason: str = ""
    related_cases: list[dict] = field(default_factory=list)
    confidence: str = "medium"  # high | medium | low
    critic_issues: list[str] = field(default_factory=list)
    risk_level: str = "L3"
    risk_banner: str = ""
    force_lawyer_cta: bool = False
    scene: str = ""
    need_slots: list[dict] = field(default_factory=list)
    waiting_for_slot: bool = False
    answer_sections: list[AnswerSectionOut] = field(default_factory=list)
    fact_task: str = ""  # 本轮内部路由，只接受枚举值，不当作用户事实或法律依据。

    def message_metadata(self) -> dict:
        """只保存会话恢复需要的展示字段，排除内部检索、路由和模型诊断信息。"""
        return {
            "mode": self.mode,
            "answer_sections": [part.model_dump(mode="json") for part in self.answer_sections],
            "sources": [SourceOut.model_validate(s).model_dump(exclude_unset=True, mode="json")
                        for s in self.sources],
            "related_cases": [CaseOut.model_validate(c).model_dump(exclude_unset=True, mode="json")
                              for c in self.related_cases],
            "confidence": self.confidence,
            "risk_level": self.risk_level,
            "risk_banner": self.risk_banner,
            "force_lawyer_cta": self.force_lawyer_cta,
            "scene": self.scene,
            "need_slots": self.need_slots,
            "waiting_for_slot": self.waiting_for_slot,
        }


def _snip(text: str, limit: int | None = None) -> str:
    """截断过长条文，保留条款实质内容，降低 prompt 体积与生成时延。"""
    t = (text or "").strip()
    lim = limit if limit is not None else settings.context_snip_chars
    if lim <= 0 or len(t) <= lim:
        return t
    return t[: lim - 1].rstrip() + "…"


def _build_context(sources: list[dict]) -> str:
    parts = []
    for i, s in enumerate(sources, start=1):
        loc = f"《{s['title']}》"
        if s.get("article"):
            loc += s["article"]
        if s.get("page"):
            loc += f" 第{s['page']}页"
        status = s.get("effective_status")
        status_tag = f"【效力状态：{status}】" if status else ""
        hier = "".join(
            x for x in [s.get("bian") or "", s.get("chapter") or "", s.get("section") or ""] if x
        )
        hier_tag = f"【结构：{hier}】" if hier else ""
        parts.append(f"[{i}] 来源：{loc}{status_tag}{hier_tag}\n{_snip(s.get('text') or '')}")
    return "\n\n".join(parts)


def _extract_citations(answer: str) -> list[int]:
    """从回答中提取 [n] 引用编号，去重保序。"""
    nums = [int(n) for n in re.findall(r"\[(\d+)\]", answer)]
    seen: set[int] = set()
    result: list[int] = []
    for n in nums:
        if n not in seen:
            seen.add(n)
            result.append(n)
    return result


def _legacy_answer(sections: list[AnswerSectionOut]) -> str:
    """由同一组已通过核验的段落生成旧客户端所用 Markdown。"""
    parts = []
    previous = None
    for section in sections:
        if section.kind == "excerpt" and previous != "excerpt":
            parts.append("**检索材料摘录**")
        if section.kind == "follow_up":
            parts.append("**还需核对**")
        if section.title:
            parts.append(f"**{section.title}**")
        parts.append(section.text)
        previous = section.kind
    return "\n\n".join(parts)


def _unanswered(reason: str, message: str, *, question: str = "", issue: str = "", task: str = "") -> RagResult:
    """无法引用时只显示固定提示及已过滤的事实追问。"""
    sections = [AnswerSectionOut(kind="notice", text=message)]
    if question:
        sections.append(AnswerSectionOut(kind="follow_up", text=question))
    return RagResult(
        answer=message + question, answer_sections=sections, confidence="low",
        routed_reason=reason, critic_issues=[issue] if issue else [], fact_task=task,
    )


def _history_window(history: list[dict] | None) -> list[dict]:
    n = max(1, settings.max_history_rounds)
    return [{"role": m["role"], "content": m["content"]} for m in (history or [])[-n:]
            if m.get("role") in ("assistant", "user")]


def answer_fast(question: str, history: list[dict] = None) -> RagResult:
    """快路径：LLM 直接回答，不检索知识库。"""
    messages = [{"role": "system", "content": FAST_SYSTEM_PROMPT}]
    messages.extend(_history_window(history))
    messages.append({"role": "user", "content": question})
    text = chat(messages, temperature=0.5, max_tokens=800)
    return RagResult(
        answer=text,
        mode="fast",
        sources=[],
        routed_reason="fast",
        confidence="medium",
    )


def answer_slow(question: str, history: list[dict] = None, *, generate=None) -> RagResult:
    """慢路径：混合检索 → 重排 → 生成 → 引用验证 → 自批评。"""
    if (settings.slot_guidance_enabled and reimbursement.applies(user_text(question))
            and not re.search(r"法条|规定|依据|法律|仲裁|起诉|违法|诉讼|《", user_text(question))):
        return _unanswered("slow:insufficient", "需要核对报销制度、审批进度和垫付凭证。")
    store = get_store()
    query = question
    pay_gap = wage_gap.extract(user_text(question)).get("claim") == wage_gap.CLAIM
    if pay_gap:
        query += " 工资克扣 工资支付"
    candidates, related_cases = store.search_with_cases(
        query, top_k=settings.retrieve_top_k, min_score=settings.min_score,
        case_k=settings.related_cases_top_k,
    )
    hits = requested_excerpts(question, answer_sources(candidates))
    targets = guide_targets(question)
    # 不向模型注入额外事实。只有完整、有效且与当前问题匹配的公开条文才进入确定性选条。
    lookup = getattr(type(store), "guide_articles", None)
    mixed_pay = pay_gap and re.search(r"解除|辞退|社保|工伤|加班|仲裁时效", user_text(question))
    chosen = []
    if (targets and (lookup or pay_gap) and generate is None and not settings.critic_enabled
            and not mixed_pay and not missing_document(question)):
        pool = answer_sources(lookup(store, targets)) if lookup else hits
        verified_hits = {(h["title"], h["article"]): h for h in pool
                         if h.get("effective_id") and h.get("effective_status") == "现行有效"
                         and match_guide(question, h) and can_select([h], [h["text"]])}
        chosen = [verified_hits[k] for k in targets if k in verified_hits][:2]
        if chosen:
            hits = chosen

    if settings.library_db and not chosen:
        pool = supplement(user_text(question), hits, settings.retrieve_top_k, consultation=True)
        hits = requested_excerpts(question, answer_sources(pool))
        if not hits and pool and pool[0].get("effective_status") == "版本受限":
            return _unanswered("slow:restricted_version", pool[0]["effective_detail"])

    if (ARTICLE_REFERENCE_RE.search(question) and re.search(r"原文|全文|照录|逐字", question)
            and re.search(r"旧版|老版|修订前|\d{4}年", user_text(question))):
        return _unanswered("slow:insufficient", "请核对指定年份的版本和当时的施行日期，当前资料不能确认该版本原文。")

    # A single explicit request may use the complete pinned text without a model call.
    # The normal render_selection path below still validates the source and its citation.
    exact = (not chosen and generate is None and len(hits) == 1 and hits[0].get("effective_id")
             and not missing_document(question)
             and re.fullmatch(r"(?:请)?(?:给出|提供|列出|查询|查阅|显示)?《[^》]+》\s*"
                              + ARTICLE_REFERENCE_RE.pattern + r"(?:的)?(?:原文|全文)[。？?]?",
                              user_text(question).strip())
             and can_select(hits, [hits[0]["text"]]))
    if exact:
        chosen = hits

    # A specifically requested article from the local archive can be shown verbatim
    # even when its legal status has not been independently verified. Keep this path
    # extractive and label the status clearly instead of asking a model to paraphrase it.
    if (settings.library_db and len(hits) == 1 and ARTICLE_REFERENCE_RE.search(question)
            and re.search(r"原文|逐字|全文|照录", question)
            and hits[0].get("effective_status") != "现行有效"
            and hits[0].get("match") == "local_fts" and not missing_document(question)):
        source = SourceOut.model_validate(hits[0]).model_dump()
        exact_text = f"{hits[0].get('text', '').strip()} [1]"
        sections = [
            AnswerSectionOut(kind="excerpt", title="资料库条文摘录", text=exact_text, source_refs=[1]),
            AnswerSectionOut(kind="validity", text="此条来自本地资料库，法规效力和适用版本尚未核验。请以官方现行文本为准。"),
        ]
        return RagResult(
            answer=_legacy_answer(sections), answer_sections=sections, sources=[source],
            routed_reason="slow:exact_local_excerpt", confidence="low",
        )

    if not hits:
        return _unanswered("slow:no_hit", "当前资料库没有找到直接相关的依据，暂时无法给出可靠结论。")

    passages = [hit["text"] if chosen else _snip(hit["text"]) for hit in hits]
    selection = can_select(hits, passages)
    if selection:
        if needed := missing_document(question):
            message = "当前资料无法核实所问的版本或约定。"
            if needed.endswith("？"):
                return _unanswered("slow:insufficient", message, question=needed)
            return _unanswered("slow:insufficient", message + needed)
        hits = follow_up_candidates(question, requested_excerpts(question, hits, summary=True))
        if not hits:
            return _unanswered("slow:no_hit", "当前资料库未找到与这项问题直接对应的条文，无法确认适用依据。")
        passages = [hit["text"] for hit in hits]
    context = _build_context(hits)
    hist = _history_window(history)
    messages = [
        {"role": "system", "content": SELECTION_PROMPT if selection else SYSTEM_PROMPT},
        *hist,
        {"role": "user", "content": f"【检索材料】\n{context}\n\n【当前问题】\n{question}"},
    ]
    offline = False
    # 直接选条和模型选条共用原文、引用和相关性校验。
    reviewed = [
        i for i, hit in enumerate(hits, 1)
        if selection and hit.get("effective_id") and hit.get("effective_status") == "现行有效" and (exact or match_guide(question, hit))
    ]
    direct = bool(chosen and reviewed)
    if generate is not None:
        raw = generate(messages, temperature=0.2, max_tokens=900)
    elif not direct:
        try:
            raw = chat(messages, temperature=0.2, max_tokens=900, json_object=True)
            offline = not raw or not raw.strip()
        except Exception as exc:
            logging.getLogger("service.rag").warning("问答模型不可用 (%s)", type(exc).__name__)
            offline = True
    follow_up = ""
    task = ""
    try:
        if direct or offline:
            if not reviewed:
                return _unanswered("slow:unavailable", "智能分析暂时不可用，已保留本次咨询，暂不作个案判断。")
            plan = ArticleSelection(sources=reviewed[:2] if direct else reviewed[:1])
        else:
            plan = parse_plan(raw, ArticleSelection if selection else EvidencePlan)
        if isinstance(plan, ArticleSelection):
            task = plan.task
            follow_up = clarification(question, plan.missing)
            has_basis = bool(plan.sources)
        else:
            has_basis = bool(plan.claims)
        if not has_basis:
            message = "现有材料缺少能直接支持判断的依据。"
            if not follow_up:
                message += "暂时不能据此判断。"
            return _unanswered("slow:insufficient", message, question=follow_up, task=task)
        if isinstance(plan, ArticleSelection):
            verified = render_selection(plan, hits, question)
        else:
            verified = render_plan(plan, hits, passages, question, extractive=not settings.critic_enabled)
        # 质检仅能提交新的证据计划，禁止用自由文本绕过逐句校验。
        critic = self_critic(plan.model_dump_json(), hits, context)
        if critic.revised_answer:
            plan = parse_plan(critic.revised_answer)
            verified = render_plan(plan, hits, passages, question, extractive=True)
        elif not critic.ok or critic.strip_citations:
            raise PlanError("critic_rejected")
    except PlanError as exc:
        message = "我没有核实到能支持结论的条文，暂时无法作出判断。"
        if str(exc) == "weak_question_match":
            message = "检索到的条文与您问的事项关联不足，暂时无法据此判断。"
        if follow_up:
            message = "现有材料不足以核实这一判断。"
        return _unanswered("slow:unverified", message, question=follow_up, issue=str(exc), task=task)

    # 模型只提交计划。分段发生在复核完成后，引用号已按首次使用顺序重排。
    sources = verified.sources
    sections = []
    if isinstance(plan, EvidencePlan):
        follow_up = validated_question(plan.follow_up)
        if plan.follow_up and not follow_up:
            critic.issues.append("follow_up_removed")
    else:
        sections, ask = reading_sections(question, sources)
        if sections:
            follow_up = ask
    extractive = not settings.critic_enabled or bool(critic.revised_answer)
    for paragraph in verified.answer.split("\n\n"):
        if paragraph == CROSS_REFERENCE_NOTICE:
            sections.append(AnswerSectionOut(kind="notice", text=paragraph))
        else:
            sections.append(AnswerSectionOut(
                kind="excerpt" if extractive else "analysis", text=paragraph,
                source_refs=_extract_citations(paragraph),
            ))
    if extractive:
        sections.append(AnswerSectionOut(
            kind="notice", text=("智能分析暂时不可用，以上是已核验条文和核对建议，未作个案判断。"
                                 if offline else "以上摘录供核对一般规则，具体情况是否符合适用条件仍需确认。"),
        ))
    if follow_up and follow_up not in question:
        sections.append(AnswerSectionOut(kind="follow_up", text=follow_up))
    if any(s["effective_status"] != "现行有效" for s in sources):
        sections.append(AnswerSectionOut(kind="validity", text="请核对事项发生时适用的法规版本。"))

    conf = confidence_label(
        hits=sources,
        verified_ratio=verified.verified_ratio,
        critic_ok=critic.ok,
        stripped=verified.stripped_citations + critic.strip_citations,
    )
    if conf == "high" and any(s["effective_status"] != "现行有效" for s in sources):
        conf = "medium"

    reason = "slow:hybrid+rerank+verify"
    if direct or offline:
        reason, conf = "slow:verified_guide", "medium"
    if exact:
        reason = "slow:verified_excerpt"
    if settings.critic_enabled:
        reason += "+critic"
    return RagResult(
        answer=_legacy_answer(sections),
        answer_sections=sections,
        mode="slow",
        fact_task=task,
        sources=sources,
        routed_reason=reason,
        related_cases=related_cases,
        confidence=conf,
        critic_issues=critic.issues,
    )


def answer(question: str, history: list[dict] = None) -> RagResult:
    """入口：路由分流。"""
    mode = route_query(question)
    if mode == "fast":
        return answer_fast(question, history)
    return answer_slow(question, history)
