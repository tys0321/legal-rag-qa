"""案件工作区（matters）请求/响应。"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictBool, field_validator


MAX_EXCERPT = 12000


class MaterialExcerpt(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_EXCERPT, pattern=r"\S")
    dates: list[str] = Field(default_factory=list)
    amounts: list[str] = Field(default_factory=list)
    ocr: StrictBool = False
    truncated: StrictBool = False


class MaterialPreview(MaterialExcerpt):
    title: str = Field(..., min_length=1, max_length=200)


class AnalysisRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_EXCERPT, pattern=r"\S")
    consent: StrictBool


class FollowUpRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    key: str = Field(min_length=1, max_length=100)
    answer: str = Field(min_length=1, max_length=1500)


class FollowUpQuestion(BaseModel):
    key: str
    source: Literal["report", "material", "case"]
    prompt: str


class FollowUpOut(BaseModel):
    questions: list[FollowUpQuestion] = Field(default_factory=list)
    report_id: int | None = None
    closed: bool


class MatterPreviewRequest(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=32)


class ChecklistItem(BaseModel):
    label: str = Field(..., min_length=1, max_length=200, pattern=r"\S")
    done: bool = False


CalendarDay = Annotated[
    str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"),
    AfterValidator(lambda value: date.fromisoformat(value).isoformat()),
]


class PersonalTask(ChecklistItem):
    due_date: CalendarDay | None = None


class GuidanceItem(BaseModel):
    kind: Literal["todo", "material", "evidence"]
    priority: Literal["overdue", "today", "upcoming", "normal"]
    title: str
    detail: str
    index: int | None = None
    due_date: CalendarDay | None = None


class ReportReview(BaseModel):
    artifact_id: int
    gaps: str
    actions: str
    notice: str = "以下内容来自最近一次 AI 初步分析，可能与当前案情有出入，需人工核对后再决定是否采纳。"


class CaseGuidance(BaseModel):
    today: CalendarDay
    closed: bool
    pending_todos: int
    missing_materials: int
    evidence_count: int
    items: list[GuidanceItem]
    report_review: ReportReview | None = None


class PersonalEvent(BaseModel):
    day: CalendarDay
    label: str = Field(..., min_length=1, max_length=300, pattern=r"\S")


class PersonalMatterMeta(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=32)
    summary: str = Field("", max_length=5000)
    claims: str = Field("", max_length=2000)
    monthly_wage: str = Field("", pattern=r"^(?:[0-9]+(?:\.[0-9]+)?)?$")
    materials: list[ChecklistItem] = Field(default_factory=list, max_length=50)
    todos: list[PersonalTask] = Field(default_factory=list, max_length=50)
    events: list[PersonalEvent] | None = Field(None, max_length=100)

    @field_validator("monthly_wage")
    @classmethod
    def positive_amount(cls, value: str) -> str:
        if value and Decimal(value) <= 0:
            raise ValueError("月薪须为正数或留空")
        return value


class MatterPreview(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    cause: str = Field(..., max_length=64)
    role_mode: Literal["user"] = "user"
    meta: PersonalMatterMeta


class MatterCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    case_no: str = Field("", max_length=64)
    cause: str = Field("", max_length=64)
    role_mode: str = Field("lawyer", max_length=32)
    status: str = Field("open", max_length=32)
    meta: dict[str, Any] = Field(default_factory=dict)


class MatterUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    case_no: str | None = Field(None, max_length=64)
    cause: str | None = Field(None, max_length=64)
    role_mode: str | None = Field(None, max_length=32)
    status: str | None = Field(None, max_length=32)
    meta: dict[str, Any] | None = None


class MatterOut(BaseModel):
    id: int
    title: str
    case_no: str = ""
    cause: str = ""
    role_mode: str = "lawyer"
    status: str = "open"
    meta: dict[str, Any] = Field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""
    artifact_count: int = 0
    deadline_count: int = 0
    overdue_count: int = 0


class ArtifactCreate(BaseModel):
    kind: str = Field(..., max_length=32)
    title: str = Field("", max_length=200)
    ref_record_id: int | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class ArtifactOut(BaseModel):
    id: int
    matter_id: int
    kind: str
    title: str = ""
    ref_record_id: int | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: str = ""


class DeadlineCreate(BaseModel):
    label: str = Field(..., min_length=1, max_length=200)
    due_date: str | None = Field(None, description="YYYY-MM-DD")
    calc_key: str = Field("", max_length=64)
    done: bool = False


class DeadlineUpdate(BaseModel):
    label: str | None = Field(None, min_length=1, max_length=200)
    due_date: str | None = None
    calc_key: str | None = None
    done: bool | None = None


class DeadlineOut(BaseModel):
    id: int
    matter_id: int
    label: str
    due_date: str | None = None
    calc_key: str = ""
    done: bool = False
    overdue: bool = False
    created_at: str = ""


class LinkRecordRequest(BaseModel):
    record_id: int
    kind: str = Field("", max_length=32, description="覆盖 kind；空则用记录自身 kind")
    title: str = Field("", max_length=200)


class ExtractRequest(BaseModel):
    text: str = Field("", max_length=50000, description="粘贴的卷宗/材料文本")
    title: str = Field("卷宗要点抽取", max_length=200)
