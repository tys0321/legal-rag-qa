"""文书模板请求/响应。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, StrictBool


class TemplateField(BaseModel):
    key: str
    label: str
    type: str = "text"
    required: bool = False
    placeholder: str = ""
    group: str = ""
    example: str = ""


class TemplateReference(BaseModel):
    label: str
    url: str


class TemplateSummary(BaseModel):
    id: str
    name: str
    category: str = ""
    description: str = ""
    field_count: int = 0
    audiences: list[str] = Field(default_factory=list)


class TemplateDetail(BaseModel):
    printable: bool = False
    checklist: list[str] = Field(default_factory=list)
    references: list[TemplateReference] = Field(default_factory=list)
    id: str
    name: str
    category: str = ""
    description: str = ""
    fields: list[TemplateField] = Field(default_factory=list)
    watermark: str = ""
    disclaimer: str = ""


class TemplateListOut(BaseModel):
    version: int = 1
    total: int = 0
    watermark: str = ""
    items: list[TemplateSummary] = Field(default_factory=list)


class TemplateFillRequest(BaseModel):
    fields: dict[str, str] = Field(default_factory=dict, description="槽位键值")


class TemplatePrintRequest(TemplateFillRequest):
    format: Literal["docx", "pdf"]
    confirmed: StrictBool


class TemplateFillOut(BaseModel):
    print_text: str = ""
    id: str
    name: str
    category: str = ""
    markdown: str
    watermark: str
    disclaimer: str
    missing_required: list[str] = Field(default_factory=list)
