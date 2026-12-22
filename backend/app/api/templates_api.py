"""文书模板 API：列表 / 详情 / 填充。"""
from __future__ import annotations

from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Response

from app.core.auth import get_current_user
from app.core.errors import AppError
from app.schemas.template import (
    TemplateDetail,
    TemplateFillOut,
    TemplateFillRequest,
    TemplateListOut,
    TemplatePrintRequest,
    TemplateSummary,
)
from app.services import export_file
from app.services import templates as tpl
from app.services.audit import log_action
from app.services.user_records import save_record

router = APIRouter(prefix="/api", tags=["templates"])


@router.get("/templates", response_model=TemplateListOut)
def list_document_templates(
    audience: str | None = None,
    _user: dict = Depends(get_current_user),
) -> TemplateListOut:
    data = tpl.list_templates(audience=audience)
    return TemplateListOut(
        version=data["version"],
        total=data["total"],
        watermark=data["watermark"],
        items=[TemplateSummary(**x) for x in data["items"]],
    )


@router.get("/templates/{template_id}", response_model=TemplateDetail)
def get_document_template(
    template_id: str,
    _user: dict = Depends(get_current_user),
) -> TemplateDetail:
    data = tpl.get_template_detail(template_id)
    return TemplateDetail(**data)


@router.post("/templates/{template_id}", response_model=TemplateFillOut)
def fill_document_template(
    template_id: str,
    req: TemplateFillRequest,
    user: dict = Depends(get_current_user),
) -> TemplateFillOut:
    result, values = tpl.prepare_draft(template_id, req.fields)
    log_action(
        user["id"],
        user["username"],
        "template_fill",
        f"id={template_id} missing={len(result['missing_required'])}",
    )
    # 附带填写值，便于历史回看时还原表单
    record_payload = {k: v for k, v in result.items() if k != "print_text"}
    record_payload["filled_fields"] = values
    save_record(
        int(user["id"]),
        "template",
        str(result.get("name") or template_id),
        "已生成文书草稿",
        record_payload,
    )
    return TemplateFillOut(**result)


@router.post("/templates/{template_id}/preview", response_model=TemplateFillOut)
def preview_document_template(
    template_id: str, req: TemplateFillRequest, response: Response, _user: dict = Depends(get_current_user),
) -> TemplateFillOut:
    response.headers["Cache-Control"] = "private, no-store"
    return TemplateFillOut(**tpl.fill_template(template_id, req.fields))


def _download(template_id: str, fmt: str, fields: dict[str, str] | None = None) -> Response:
    blocks = tpl.print_blocks(template_id, fields)
    name = blocks[0][1] + ("（空白）" if fields is None else "") + "." + fmt
    if fmt == "docx":
        body = export_file.word_blocks(blocks)
        mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        body = export_file.pdf_blocks(blocks)
        mime = "application/pdf"
    return Response(body, media_type=mime, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
        "Cache-Control": "private, no-store",
    })


@router.get("/templates/{template_id}/blank", response_class=Response)
def blank_document_template(
    template_id: str, format: Literal["docx", "pdf"] = "docx", _user: dict = Depends(get_current_user),
) -> Response:
    return _download(template_id, format)


@router.post("/templates/{template_id}/print", response_class=Response)
def print_document_template(
    template_id: str, req: TemplatePrintRequest, _user: dict = Depends(get_current_user),
) -> Response:
    if not req.confirmed:
        raise AppError("请先核对并确认文书内容", 422)
    return _download(template_id, req.format, req.fields)
