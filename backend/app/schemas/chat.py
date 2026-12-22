"""对话相关请求/响应模型。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, PositiveInt


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000, description="用户提问")
    session_id: str | None = Field(None, description="会话 ID，缺省则新建会话")
    scene: str | None = Field(None, description="可选场景标签")
    skip_slots: bool = Field(False, description="跳过槽位追问，直接回答")


class SourceOut(BaseModel):
    id: str
    doc_id: str
    title: str
    category: str
    article: str = ""
    page: int = 0
    text: str
    score: float
    match: str | None = None
    effective_status: str = ""
    effective_detail: str = ""
    effective_id: str = ""


class CaseOut(BaseModel):
    id: str
    doc_id: str
    title: str
    category: str
    text: str
    score: float


class SlotOptionOut(BaseModel):
    key: str
    label: str


class SlotNeedOut(BaseModel):
    key: str
    prompt: str
    options: list[SlotOptionOut] = []


class AnswerSectionOut(BaseModel):
    """已核验正文和服务端提示的分段视图，引用编号从 1 开始，对应最终 sources。"""

    kind: Literal["guide", "materials", "excerpt", "analysis", "follow_up", "notice", "validity"]
    title: str = ""
    text: str = Field(min_length=1)
    source_refs: list[PositiveInt] = Field(default_factory=list)
    items: list[str] = Field(default_factory=list, description="材料建议的独立条目")


class ChatResponse(BaseModel):
    session_id: str
    answer: str
    answer_sections: list[AnswerSectionOut] = Field(default_factory=list)
    mode: str  # fast | slow | slot | risk_block
    sources: list[SourceOut] = []
    disclaimer: str
    routed_reason: str
    related_cases: list[CaseOut] = []
    confidence: str = "medium"  # high | medium | low
    critic_issues: list[str] = []
    risk_level: str = "L3"
    risk_banner: str = ""
    force_lawyer_cta: bool = False
    scene: str = ""
    need_slots: list[SlotNeedOut] = []
    waiting_for_slot: bool = False
    message_id: int | None = Field(None, description="助手消息 ID，用于反馈")


class FeedbackRequest(BaseModel):
    rating: str = Field(..., description="useful | useless")
    comment: str = Field("", max_length=500)


class FeedbackOut(BaseModel):
    id: int
    message_id: int
    user_id: int
    rating: str
    comment: str = ""
    created_at: str = ""


class ClearSessionRequest(BaseModel):
    session_id: str


class ClearSessionResponse(BaseModel):
    ok: bool = True
