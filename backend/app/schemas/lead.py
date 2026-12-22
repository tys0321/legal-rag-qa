"""案源广场请求/响应模型。"""
from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator


class LeadDraftRequest(BaseModel):
    """草稿只接收咨询正文，不接收联系方式或分享授权。"""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str = Field(..., min_length=2, max_length=120)
    summary: str = Field("", max_length=4000)
    scene: str = Field("", max_length=64)
    region: str = Field("", max_length=64)


class LeadCreateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(..., min_length=2, max_length=120)
    summary: str = Field(..., min_length=4, max_length=4000)
    scene: str = Field(..., min_length=2, max_length=64)
    region: str = Field(..., min_length=2, max_length=64)
    contact: str = Field(..., min_length=5, max_length=64, description="联系方式，服务端脱敏存储")
    allow_push: StrictBool = False
    firm_visible: StrictBool = False
    publish: StrictBool = Field(False, description="默认保存草稿，明确传 true 才发布")

    @field_validator("contact")
    @classmethod
    def check_contact(cls, value: str) -> str:
        if "*" in value or (value.isdigit() and not re.fullmatch(r"1[3-9][0-9]{9}", value)):
            raise ValueError("请填写有效的 11 位手机号或其他未遮盖的联系方式")
        return value


class LeadStatusRequest(BaseModel):
    status: str = Field(..., description="已发布咨询的目标状态，草稿发布请使用 /publish")


class LeadContactRequest(BaseModel):
    channel: str = Field("inbox", description="inbox|virtual_number")
    message: str = Field("", max_length=2000)


class LeadEventOut(BaseModel):
    id: int
    lead_id: int
    actor_id: int | None = None
    event_type: str
    detail: str = ""
    created_at: str = ""


class LeadOut(BaseModel):
    id: int
    user_id: int
    scene: str
    region: str
    title: str
    summary: str
    status: str
    claimed_by: int | None = None
    firm_visible: bool = False
    contact_masked: str = ""
    allow_push: bool = True
    match_score: float = 0.0
    virtual_number: str = ""
    created_at: str = ""
    updated_at: str = ""
    events: list[LeadEventOut] = Field(default_factory=list)


class LeadListOut(BaseModel):
    items: list[LeadOut]
