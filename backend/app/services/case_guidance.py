"""根据本人保存的清单生成建议。仅比较用户设置的计划日期，报告始终单独展示。"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from pydantic import BaseModel, Field, ValidationError

from app.schemas.chat import SourceOut
from app.schemas.matter import (
    CaseGuidance, ChecklistItem, GuidanceItem, MaterialExcerpt, PersonalTask, ReportReview,
)


class SavedAnalysis(BaseModel):
    """历史报告没有来源标记。配合受限的写入路径，核对初步分析的完整结构。"""

    facts: str = Field(pattern=r"\S")
    gaps: str = Field(pattern=r"\S")
    analysis: str = Field(pattern=r"\S")
    actions: str = Field(pattern=r"\S")
    sources: list[SourceOut] = Field(min_length=1)
    risk_level: str = Field(pattern=r"^L[23]$")


def local_today() -> date:
    return datetime.now(timezone(timedelta(hours=8))).date()


def _todo(item: PersonalTask, index: int, today: date) -> GuidanceItem:
    result = GuidanceItem(
        kind="todo", priority="normal", title=item.label, index=index,
        due_date=item.due_date, detail="请确认下一步如何办理，按需设置计划日期。",
    )
    if not item.due_date:
        return result
    days = (date.fromisoformat(item.due_date) - today).days
    if days < 0:
        result.priority = "overdue"
        result.detail = "已过你设定的计划日期，请确认是否完成或调整计划。"
    elif days == 0:
        result.priority = "today"
        result.detail = "今天是你设定的计划日期，请核对进度。"
    elif days <= 7:
        result.priority = "upcoming"
        result.detail = f"距你设定的计划日期还有 {days} 天，请提前准备。"
    else:
        result.detail = "已设置计划日期，按需提前准备。"
    return result


def pending_items(meta: dict, key: str, model: type[ChecklistItem]):
    items = meta.get(key)
    for index, raw in enumerate(items if isinstance(items, list) else []):
        try:
            item = model.model_validate(raw)
        except ValidationError:
            continue
        if not item.done:
            yield index, item


def build(matter: dict, artifacts: list[dict]) -> CaseGuidance:
    today = local_today()
    meta = matter.get("meta") or {}
    tasks = [_todo(t, i, today) for i, t in pending_items(meta, "todos", PersonalTask)]
    tasks.sort(key=lambda item: (item.due_date is None, item.due_date))
    missing = [
        GuidanceItem(
            kind="material", priority="normal", title=m.label, index=i,
            detail="清单尚未勾选，请检查手头材料，备齐后再标记。",
        )
        for i, m in pending_items(meta, "materials", ChecklistItem)
    ]
    result = CaseGuidance(
        today=today.isoformat(), closed=matter.get("status") == "closed",
        pending_todos=len(tasks), missing_materials=len(missing), evidence_count=0, items=[],
    )
    ocr = truncated = False
    for artifact in artifacts:
        payload = artifact["payload"]
        try:
            if artifact["kind"] == "evidence":
                evidence = MaterialExcerpt.model_validate(payload)
                result.evidence_count += 1
                ocr |= evidence.ocr
                truncated |= evidence.truncated
            elif artifact["kind"] == "opinion" and not result.closed and not result.report_review:
                report = SavedAnalysis.model_validate(payload)
                result.report_review = ReportReview(
                    artifact_id=artifact["id"], gaps=report.gaps, actions=report.actions,
                )
        except ValidationError:
            continue
    if result.closed:
        return result

    result.items = [t for t in tasks if t.priority != "normal"] + missing
    if result.evidence_count:
        detail = "请对照原件核实日期、金额和出处。"
        if ocr:
            detail += "部分摘录由文字识别生成，请检查错漏。"
        if truncated:
            detail += "有摘录被截断，请留存完整原件。"
        result.items.append(GuidanceItem(
            kind="evidence", priority="normal",
            title=f"核对已保存的 {result.evidence_count} 份材料摘录", detail=detail,
        ))
    result.items.extend(t for t in tasks if t.priority == "normal")
    return result
