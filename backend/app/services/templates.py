"""文书模板：配置化加载 + 槽位填充 → Markdown。"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from app.core.config import PROJECT_ROOT
from app.core.errors import AppError
from app.services import form_layout

_CATALOG_PATH = PROJECT_ROOT / "configs" / "document_templates.json"
_CACHE: dict | None = None

_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")

DEFAULT_WATERMARK = "AI 生成草稿，须律师审核"
DEFAULT_DISCLAIMER = (
    "本文件由 AI 根据用户填写内容套用模板生成，仅供一般性参考，"
    "不构成正式法律文书或律师意见。使用前请咨询执业律师并根据个案修改。"
)


_CACHE_MTIME: float | None = None


def load_catalog() -> dict:
    """按文件修改时间自动失效缓存，改配置后无需重启。"""
    global _CACHE, _CACHE_MTIME
    path = Path(_CATALOG_PATH)
    if not path.exists():
        raise AppError("文书模板配置缺失", 503)
    mtime = path.stat().st_mtime
    if _CACHE is None or _CACHE_MTIME != mtime:
        _CACHE = json.loads(path.read_text(encoding="utf-8"))
        _CACHE_MTIME = mtime
    return _CACHE


def reload_catalog() -> dict:
    global _CACHE, _CACHE_MTIME
    _CACHE = None
    _CACHE_MTIME = None
    return load_catalog()


def _templates() -> list[dict]:
    return list(load_catalog().get("templates") or [])


def watermark() -> str:
    return str(load_catalog().get("watermark") or DEFAULT_WATERMARK)


def disclaimer() -> str:
    return str(load_catalog().get("disclaimer") or DEFAULT_DISCLAIMER)


def list_templates(audience: str | None = None) -> dict:
    items = []
    aud = (audience or "").strip().lower()
    for t in _templates():
        audiences = t.get("audiences")
        if aud and audiences:
            allowed = {str(x).lower() for x in audiences}
            if aud not in allowed:
                continue
        fields = t.get("fields") or []
        items.append(
            {
                "id": t["id"],
                "name": t.get("name") or t["id"],
                "category": t.get("category") or "",
                "description": t.get("description") or "",
                "field_count": len(fields),
                "audiences": list(audiences or []),
            }
        )
    return {
        "version": int(load_catalog().get("version") or 1),
        "total": len(items),
        "watermark": watermark(),
        "items": items,
    }


def get_template(template_id: str) -> dict:
    for t in _templates():
        if t.get("id") == template_id:
            return t
    raise AppError(f"未找到文书模板: {template_id}", 404)


_PERSONAL_TEMPLATES = {"civil_complaint", "labor_arbitration", "consumer_complaint"}
_MAX_DRAFT = 20_000


def personal_draft(title: str, payload: dict) -> dict:
    """个人案件只保存可见草稿内容，不保存表单、来源记录或其他附带数据。"""
    template_id = payload.get("template_id")
    if set(payload) != {"template_id", "markdown"}:
        raise AppError("文书只接受模板编号和草稿正文", 400)
    if not isinstance(template_id, str) or template_id not in _PERSONAL_TEMPLATES:
        raise AppError("此模板不支持保存到个人案件", 400)
    template = get_template(template_id)
    if title != template.get("name") or "user" not in template.get("audiences", []):
        raise AppError("请核对个人文书的模板名称", 400)
    text = payload["markdown"]
    stamp = watermark()
    prefix = f"> {stamp}\n\n"
    if not isinstance(text, str) or len(text.removeprefix(prefix)) > _MAX_DRAFT:
        raise AppError("文书正文不得超过 20000 字", 422)
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", text):
        raise AppError("草稿包含不支持的控制字符，请检查正文", 422)
    if not text.replace(stamp, "").replace(">", "").strip():
        raise AppError("请填写文书正文", 422)
    # 与预览页相同，只认可完整独立的提示行，正文仅提及水印文字时补回。
    if not any(line.strip() == f"> {stamp}" for line in text.split("\n")):
        text = prefix + text
    return {"template_id": template_id, "markdown": text}


def get_template_detail(template_id: str) -> dict:
    t = get_template(template_id)
    fields = []
    for f in t.get("fields") or []:
        fields.append(
            {
                "key": f.get("key") or "",
                "label": f.get("label") or f.get("key") or "",
                "type": f.get("type") or "text",
                "required": bool(f.get("required")),
                "group": f.get("group", ""),
                "example": f.get("example", ""),
                "placeholder": f.get("placeholder") or "",
            }
        )
    return {
        "id": t["id"],
        "name": t.get("name") or t["id"],
        "category": t.get("category") or "",
        "description": t.get("description") or "",
        "fields": fields,
        "checklist": t.get("checklist", []),
        "references": t.get("references", []),
        "printable": bool(t.get("printable")),
        "watermark": watermark(),
        "disclaimer": disclaimer(),
    }


def _render(body: str, values: dict[str, str]) -> str:
    def repl(m: re.Match[str]) -> str:
        key = m.group(1)
        val = values.get(key)
        if val is None or str(val).strip() == "":
            return "【待填写】"
        return str(val).strip()

    return _PLACEHOLDER_RE.sub(repl, body)


_PHONE_RE = re.compile(r"1[3-9]\d{9}|0\d{2,3}-?\d{7,8}(?:(?:-|转|分机|ext\.?|x|#)\d{1,8})?", re.I | re.ASCII)
_DATE_RE = re.compile(r"\d{4}(?:-\d{2}-\d{2}|/\d{1,2}/\d{1,2}|年\d{1,2}月\d{1,2}日)", re.ASCII)
_BAD_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _is_date(value: str) -> bool:
    if not _DATE_RE.fullmatch(value):
        return False
    try:
        date(*map(int, re.findall(r"\d+", value)))
        return True
    except ValueError:
        return False


def checked_fields(t: dict, fields: dict[str, str], *, printing: bool = False) -> dict[str, str]:
    values = {}
    for field in t["fields"]:
        key, label = field["key"], field["label"]
        value = fields.get(key, "").replace("\r\n", "\n").replace("\r", "\n").strip()
        if not value:
            continue
        if _BAD_TEXT.search(value) or (t.get("printable") and field["type"] == "text" and "\n" in value):
            raise AppError(f"请检查“{label}”的换行或特殊字符", 422)
        if key != "merchant_contact" and re.search(r"phone|mobile|tel|电话|手机|联系方式", key + label, re.I):
            number = re.sub(r"[\s()（）]", "", value).removeprefix("+86")
            if not _PHONE_RE.fullmatch(number):
                raise AppError(f"请检查“{label}”，填写11位手机号或带区号的座机", 400)
        if t.get("printable"):
            if key.endswith(("date", "birth", "deadline")) and not _is_date(value):
                raise AppError(f"请检查“{label}”，例如 2026-05-08", 422)
            if key == "copies" and not re.fullmatch(r"[1-9][0-9]{0,2}", value):
                raise AppError("副本份数须为 1 至 999 的整数", 422)
            if printing and re.search(r"示例[甲乙丙市商科民证]|010-0000000[01]|【待填写】|\{\{\w+\}\}", value):
                raise AppError(f"请将“{label}”中的示例或占位文字替换为实际内容", 422)
        values[key] = value
    if sum(map(len, values.values())) > _MAX_DRAFT:
        raise AppError("填写内容不得超过 20000 字", 422)
    if printing:
        missing = [f["label"] for f in t["fields"] if f["required"] and f["key"] not in values]
        if missing:
            raise AppError("请先补齐：" + "、".join(missing), 422)
    return values


def print_blocks(template_id: str, fields: dict[str, str] | None = None) -> list[tuple[str, str]]:
    t = get_template(template_id)
    if not (t.get("printable") and "user" in t["audiences"]):
        raise AppError("此模板仅支持草稿", 403)
    clean = None if fields is None else checked_fields(t, fields, printing=True)
    return form_layout.paragraphs(t, clean)


def fill_template(template_id: str, field_values: dict[str, str] | None = None) -> dict:
    return prepare_draft(template_id, field_values)[0]


def prepare_draft(template_id: str, field_values: dict[str, str] | None) -> tuple[dict, dict[str, str]]:
    t = get_template(template_id)
    values = checked_fields(t, field_values or {})
    missing = [f["key"] for f in t["fields"] if f["required"] and f["key"] not in values]
    print_text = ""
    if t.get("printable"):
        blocks = form_layout.paragraphs(t, values)
        print_text = "\n".join(text for _, text in blocks)
        markdown = form_layout.draft_markdown(blocks, watermark(), disclaimer())
    else:
        markdown = _render(t["body"], dict(values, watermark=watermark(), disclaimer=disclaimer())).strip() + "\n"
    return {
        "id": t["id"],
        "name": t["name"],
        "category": t["category"],
        "markdown": markdown,
        "print_text": print_text,
        "watermark": watermark(),
        "disclaimer": disclaimer(),
        "missing_required": missing,
    }, values
