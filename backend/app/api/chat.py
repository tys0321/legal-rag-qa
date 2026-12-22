"""对话路由（瘦路由：鉴权 + 参数校验 + 响应转换）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.auth import get_current_user
from app.core.errors import AppError
from app.repositories import feedbacks as feedback_repo
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ClearSessionRequest,
    ClearSessionResponse,
    FeedbackOut,
    FeedbackRequest,
    SlotNeedOut,
)
from app.services.audit import log_action
from app.services.chat_service import get_chat_service

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat_endpoint(req: ChatRequest, user: dict = Depends(get_current_user)) -> ChatResponse:
    """对话：风险分级 → 槽位 → 检索生成（按用户隔离会话）。"""
    if not req.message.strip():
        raise AppError("消息不能为空", 400)

    # 已认证法律从业者跳过面向普通人的低级槽位追问
    pro_roles = {"lawyer", "judge", "prosecutor"}
    skip_slots = bool(req.skip_slots) or str(user.get("role") or "").lower() in pro_roles

    try:
        result, sid, message_id = get_chat_service().ask(
            req.message,
            req.session_id,
            user["id"],
            scene=req.scene,
            skip_slots=skip_slots,
        )
    except AppError:
        raise
    except ValueError as exc:
        if str(exc) == "会话不存在":
            raise AppError("会话不存在，请新建咨询后重试。", 404) from exc
        raise AppError("暂时无法处理这条咨询，请稍后重试。", 503) from exc
    except Exception as exc:  # noqa: BLE001
        raise AppError("咨询服务暂时不可用，请稍后重试。", 503) from exc

    return ChatResponse(
        session_id=sid,
        answer=result.answer,
        answer_sections=result.answer_sections,
        mode=result.mode,
        sources=result.sources,
        disclaimer=result.disclaimer,
        routed_reason=result.routed_reason,
        related_cases=result.related_cases,
        confidence=result.confidence,
        critic_issues=result.critic_issues or [],
        risk_level=result.risk_level,
        risk_banner=result.risk_banner,
        force_lawyer_cta=result.force_lawyer_cta,
        scene=result.scene or "",
        need_slots=[SlotNeedOut(**s) for s in (result.need_slots or [])],
        waiting_for_slot=result.waiting_for_slot,
        message_id=message_id,
    )


@router.post("/chat/{message_id}/feedback", response_model=FeedbackOut)
def chat_feedback(
    message_id: int,
    req: FeedbackRequest,
    user: dict = Depends(get_current_user),
) -> FeedbackOut:
    row = feedback_repo.upsert_feedback(
        message_id=message_id,
        user_id=user["id"],
        rating=req.rating,
        comment=req.comment,
    )
    log_action(
        user["id"],
        user["username"],
        "chat_feedback",
        f"message_id={message_id} rating={row.get('rating')}",
    )
    return FeedbackOut(
        id=int(row["id"]),
        message_id=int(row["message_id"]),
        user_id=int(row["user_id"]),
        rating=str(row["rating"]),
        comment=str(row.get("comment") or ""),
        created_at=str(row.get("created_at") or ""),
    )


@router.post("/session/clear", response_model=ClearSessionResponse)
def clear_session(req: ClearSessionRequest, user: dict = Depends(get_current_user)) -> ClearSessionResponse:
    get_chat_service().delete(req.session_id, user["id"])
    return ClearSessionResponse(ok=True)
