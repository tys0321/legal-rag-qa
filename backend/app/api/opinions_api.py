"""法律意见书 API。"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.auth import get_current_user
from app.core.errors import AppError
from app.schemas.chat import SourceOut
from app.schemas.opinion import OpinionOut, OpinionRequest
from app.services.audit import log_action
from app.services.matters import link_record
from app.services.opinion import generate_opinion
from app.services.user_records import save_record

router = APIRouter(prefix="/api", tags=["opinions"])


@router.post("/opinions/generate", response_model=OpinionOut)
def create_opinion(req: OpinionRequest, user: dict = Depends(get_current_user)) -> OpinionOut:
    try:
        result = generate_opinion(
            fact_summary=req.fact_summary,
            scene=req.scene,
            question=req.question,
            slot_answers=req.slot_answers,
            mode=req.mode,
        )
    except AppError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise AppError("本次未生成草稿，原表单仍可编辑。请稍后重试。", 503) from exc

    log_action(
        user["id"],
        user["username"],
        "opinion_generate",
        f"mode={result.mode} scene={req.scene} risk={result.risk_level} blocked={result.blocked}",
    )
    sources_out: list[SourceOut] = []
    for s in result.sources:
        if not isinstance(s, dict):
            continue
        sources_out.append(
            SourceOut(
                id=str(s.get("id") or ""),
                doc_id=str(s.get("doc_id") or ""),
                title=str(s.get("title") or ""),
                category=str(s.get("category") or ""),
                article=str(s.get("article") or ""),
                page=int(s.get("page") or 0),
                text=str(s.get("text") or ""),
                score=float(s.get("score") or 0),
                match=s.get("match"),
                effective_status=str(s.get("effective_status") or ""),
                effective_detail=str(s.get("effective_detail") or ""),
                effective_id=str(s.get("effective_id") or ""),
            )
        )
    out = OpinionOut(
        scene=result.scene,
        risk_level=result.risk_level,
        blocked=result.blocked,
        title=result.title,
        mode=result.mode,
        sections=result.sections,
        markdown=result.markdown,
        sources=sources_out,
        confidence=result.confidence,
        watermark=result.watermark,
        disclaimer=result.disclaimer,
    )
    if not result.blocked:
        rid = save_record(
            int(user["id"]),
            "opinion",
            (result.title or f"{req.scene}意见书")[:200],
            f"{result.mode} · 风险 {result.risk_level} · 置信度 {result.confidence}",
            out.model_dump(),
        )
        out.record_id = rid
        if req.matter_id and rid:
            link_record(
                int(user["id"]),
                req.matter_id,
                rid,
                kind="opinion",
                title=(result.title or "意见书草稿")[:200],
            )
    return out
