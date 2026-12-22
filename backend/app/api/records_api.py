"""用户工作记录。"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.auth import get_current_user
from app.core.errors import AppError
from app.services import user_records as records
from app.services.effective import refresh_sources

router = APIRouter(prefix="/api", tags=["records"])


@router.get("/records")
def list_user_records(
    kind: str,
    page: int = 1,
    page_size: int = 10,
    q: str = "",
    user: dict = Depends(get_current_user),
) -> dict:
    if kind not in records.KINDS:
        raise AppError("未知记录类型", 400)
    return records.list_records(
        int(user["id"]),
        kind,
        page=page,
        page_size=page_size,
        q=q,
    )


@router.get("/records/{record_id}")
def get_user_record(record_id: int, user: dict = Depends(get_current_user)) -> dict:
    row = records.get_record(int(user["id"]), record_id)
    if not row:
        raise AppError("记录不存在", 404)
    if isinstance(row.get("payload"), dict):
        return {**row, "payload": refresh_sources(row["payload"])}
    return row


@router.delete("/records/{record_id}")
def delete_user_record(record_id: int, user: dict = Depends(get_current_user)) -> dict:
    ok = records.delete_record(int(user["id"]), record_id)
    if not ok:
        raise AppError("记录不存在", 404)
    return {"ok": True}


@router.delete("/records")
def clear_user_records(kind: str, user: dict = Depends(get_current_user)) -> dict:
    if kind not in records.KINDS:
        raise AppError("未知记录类型", 400)
    deleted = records.delete_records_by_kind(int(user["id"]), kind)
    return {"ok": True, "deleted": deleted}
