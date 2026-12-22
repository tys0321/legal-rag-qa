"""对话服务层：风险分级 → 槽位引导 → RAG（按用户隔离）。"""
from __future__ import annotations

import logging
import re

from app.core.config import settings
from app.repositories.sessions import SessionStore, get_session_store
from app.services.rag import DISCLAIMER, RagResult, answer
from app.services.risk import classify_risk, l1_safe_reply
from app.services import slots as slot_svc
from app.services import reimbursement, wage_gap
from app.services.consultation_context import asks_for_detail, enrich_question
from app.services.consultation_questions import clarify_unanswered
from app.services.publication_actions import publication_help
from app.services.reading_guides import guide_targets
from app.services.fact_finding import needs_help, asks_for_proof, new_dispute, missing_records, reports_record

logger = logging.getLogger("service.chat")


class ChatService:
    """封装一次对话的完整业务逻辑。"""

    def __init__(self, sessions: SessionStore | None = None) -> None:
        self.sessions = sessions or get_session_store()

    def ask(
        self,
        message: str,
        session_id: str | None,
        user_id: int,
        *,
        scene: str | None = None,
        skip_slots: bool = False,
    ) -> tuple[RagResult, str, int | None]:
        message = message.strip()
        sid = session_id
        history: list[dict] = []
        if sid:
            sess = self.sessions.get(sid, user_id)
            if not sess:
                raise ValueError("会话不存在")
            history = self.sessions.messages(sid, user_id)
        else:
            sid = self.sessions.create(user_id, first_message=message)

        def _persist(result: RagResult) -> int | None:
            self.sessions.append(sid, "user", message, user_id)
            return self.sessions.append(
                sid, "assistant", result.answer, user_id, metadata=result.message_metadata()
            )

        state = slot_svc.get_session_slots(sid)
        previous = state.get("scene") or ""
        current_scene, reset = slot_svc.resolve_topic(message, scene, previous)
        if not reset and new_dispute(message, state.get("slots") or {}):
            current_scene, reset = scene or slot_svc.detect_scene(message) or "", True
        filled = {} if reset else dict(state.get("slots") or {})
        # 仅使用本话题的用户陈述，避免旧案情、选项及风险带入新问题。
        start = len(history) if reset else int(filled.get("_start", 0))
        topic = history[start:]
        waiting = filled.get("_waiting")
        if waiting is None:  # 兼容升级前尚未答完的追问
            waiting = bool(not reset and previous and slot_svc.missing_slots(previous, filled))
        # 选项文字包含其他场景关键词时，优先按上一轮实际提问解释。
        if previous and state.get("slots", {}).get("_waiting") and not scene and re.fullmatch(
            r"(?:选(?:项)?\s*)?[A-Ca-c](?:[.、．:：\s]+.*)?", message
        ):
            current_scene, waiting = previous, True
            filled = dict(state["slots"])
            start = int(filled.get("_start", 0))
            topic = history[start:]
        risk = classify_risk(message)
        for turn in reversed(topic):
            if risk.block_answer:
                break
            if turn["role"] == "user":
                prior = classify_risk(turn["content"])
                if prior.level < risk.level:  # L1 优先于 L2，L2 优先于 L3
                    risk = prior

        def save_state(asking: bool) -> None:
            slot_svc.save_session_slots(sid, current_scene, {**filled, "_start": start, "_waiting": asking})

        if risk.block_answer:
            result = RagResult(
                answer=l1_safe_reply(),
                mode="risk_block",
                sources=[],
                disclaimer=DISCLAIMER,
                routed_reason=f"risk:{risk.level}:{risk.reason}",
                confidence="low",
                risk_level=risk.level,
                risk_banner=risk.banner,
                force_lawyer_cta=risk.force_lawyer_cta,
            )
            save_state(False)
            return result, sid, _persist(result)

        # 正常对话不应被重新带回已结束或跳过的引导流程。
        if current_scene and settings.slot_guidance_enabled and not skip_slots:
            # 同一场景内改问独立事项也不能套用上一案已填的合同、工龄等事实。
            if topic and slot_svc.separate_issue(current_scene, message, filled):
                filled, topic, start, waiting = {}, [], len(history), False
                risk = classify_risk(message)
            # 兼容旧版已问到“工龄 / 主要诉求”的会话。先按当时的题目接收选项，再恢复首问。
            prior = topic[0]["content"] if waiting and topic and topic[0]["role"] == "user" else ""
            filled = slot_svc.update_slots(current_scene, message, filled, waiting)
            if prior and current_scene == "劳动用工" and not (state.get("slots") or {}).get("claim"):
                original_pay = wage_gap.extract(prior)
                if original_pay.get("claim") and not slot_svc.is_direct_lookup(prior):
                    filled = {**original_pay, **filled, "claim": wage_gap.CLAIM}
            guide = waiting or (not topic and slot_svc.should_guide(message, current_scene))
            missing = slot_svc.missing_slots(current_scene, filled) if guide else []
            if asks_for_proof(message) or (
                missing and missing[0]["key"] in {"proof", "evidence", "product"}
                and (missing_records(message) or reports_record(message) or filled.get("demand") == "换货")
            ):
                missing = []
            # 明确的规则问题先解释，再在答复中追问。保留会直接改变下一步的专门问题。
            if missing and not waiting and guide_targets(message):
                key = missing[0]["key"]
                if not (
                    key in {"pay_reason", "insurance_record"}
                    or (key == "injury" and not re.search(r"医疗费|治疗费|受伤|保险|误工", message))
                    or (key == "has_contract" and filled.get("claim") == "拖欠工资 / 加班费")
                    or (key == "has_lease" and filled.get("dispute") in {"押金退还", "租期或续租"})
                    or (key == "timeline" and "拒绝" in message)
                ):
                    missing = []
            if missing and topic:
                asked = [(m.get("metadata") or {}).get("need_slots") or [] for m in topic if m["role"] == "assistant"]
                if any(items and items[0].get("key") == missing[0]["key"] for items in asked):
                    missing = []
            if missing:
                result = RagResult(
                    answer=slot_svc.build_slot_question(current_scene, missing),
                    mode="slot",
                    sources=[],
                    disclaimer=DISCLAIMER,
                    routed_reason=f"slot:{current_scene}",
                    confidence="medium",
                    risk_level=risk.level,
                    risk_banner=risk.banner,
                    force_lawyer_cta=risk.force_lawyer_cta,
                    scene=current_scene,
                    need_slots=slot_svc.need_slots_payload(missing),
                    waiting_for_slot=True,
                )
                save_state(True)
                return result, sid, _persist(result)

        enriched, indices = enrich_question(
            message, topic, filled, current_scene, waiting=waiting, skip_slots=skip_slots,
        )
        if current_scene and any(not key.startswith("_") for key in filled):
            ctx = slot_svc.slots_context_text(current_scene, filled)
            enriched += f"\n\n【案情要素】\n{ctx}"

        # 同话题的用户事实已在问题中。避免旧回答、已更正的事实随历史再次进入模型。
        try:
            result = answer(enriched, [])
        except Exception:
            logger.exception("问答处理失败")
            raise

        original = enriched.split("\n", 1)[0]
        online_help = publication_help(enriched)
        personal = online_help or waiting or len(indices) > 1 or needs_help(message) or slot_svc.should_guide(original, current_scene) or (
            not current_scene and not slot_svc.is_direct_lookup(original)
            and re.search(r"我|对方|怎么[办做]|怎么处理|如何维权", original)
        ) or reimbursement.applies(enriched) or (
            not result.sources and not slot_svc.is_direct_lookup(original)
            and re.search(r"一直拖|不给|不肯|不退|拒绝|不回|怎么办|咋办|怎么办理|怎么维权|不还|拖欠|没动静", original)
        )
        if personal and settings.slot_guidance_enabled and (
            online_help or not skip_slots or waiting or asks_for_proof(message) or reimbursement.applies(enriched)
        ):
            clarify_unanswered(result, enriched, filled, topic, current_scene, allow_question=not skip_slots)

        result.risk_level = risk.level
        result.risk_banner = risk.banner
        result.force_lawyer_cta = risk.force_lawyer_cta
        result.scene = current_scene
        result.need_slots = []
        result.waiting_for_slot = False
        filled["_context"] = indices
        filled["_clarifying"] = asks_for_detail(result.mode, result.answer)

        save_state(False)
        mid = _persist(result)
        return result, sid, mid

    def list(self, user_id: int) -> list[dict]:
        return self.sessions.list_sessions(user_id)

    def messages(self, session_id: str, user_id: int) -> list[dict]:
        return self.sessions.messages(session_id, user_id)

    def rename(self, session_id: str, title: str, user_id: int) -> bool:
        return self.sessions.rename(session_id, title, user_id)

    def delete(self, session_id: str, user_id: int) -> bool:
        return self.sessions.delete(session_id, user_id)


_chat_service: ChatService | None = None


def get_chat_service() -> ChatService:
    global _chat_service
    if _chat_service is None:
        _chat_service = ChatService()
    return _chat_service
