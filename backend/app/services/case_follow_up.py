"""从本案清单与报告整理追问。仅保存本人回答，不自动分析或改写案情。"""
from __future__ import annotations

import hashlib
import re
import threading
from typing import Literal

from pydantic import ValidationError

from app.core.errors import AppError
from app.repositories import matters
from app.services import wage_gap
from app.schemas.matter import ChecklistItem, FollowUpOut, FollowUpQuestion, FollowUpRequest
from app.services.case_guidance import SavedAnalysis, pending_items
from app.services.personal_analysis import report_questions, safe_question

_FOCUS = {
    "劳动用工": "你与单位的约定和实际履行情况有哪些差异？请说明涉及的时间与金额。",
    "房屋租赁": "租约中与争议相关的约定是什么？交接、付款或退款进展如何？",
    "婚姻家事": "双方对哪些事项已有约定，哪些仍有分歧？",
    "交通事故": "事故经过、处理记录与实际支出中，哪些部分双方还未确认？",
    "消费维权": "购买时商家如何承诺，实际交付和售后处理有什么不同？",
    "行政诉讼": "你何时通过什么方式获知相关决定或答复？是否留存了对应记录？",
    "合同纠纷": "双方分别约定了哪些义务，已完成和未完成的部分有哪些？",
}
_PROGRESS = "最近有哪些新进展或需要更正的事实？请尽量注明时间。"
_answer_lock = threading.Lock()


def questions(user_id: int, matter_id: int) -> FollowUpOut:
    matter = matters.get_matter(user_id, matter_id)
    if not matter or matter["role_mode"] != "user":
        raise AppError("案件不存在", 404)
    result = FollowUpOut(closed=matter["status"] != "open")
    if result.closed:
        return result

    seen: set[str] = {_PROGRESS}
    prompts: list[str] = []
    for item in matters.guidance_artifacts(user_id, matter_id, follow_up=True):
        payload = item["payload"]
        if item["kind"] == "followup":
            if isinstance(payload.get("prompt"), str) and payload.get("answer"):
                seen.add(payload["prompt"])
        elif item["kind"] == "opinion" and result.report_id is None:
            try:
                report = SavedAnalysis.model_validate(payload)
            except ValidationError:
                continue
            result.report_id = item["id"]
            prompts = report_questions(payload.get("questions"))
            # 旧报告没有单独的追问字段。保留一条完整待核实事项供用户回应。
            if not prompts and "questions" not in payload and safe_question(report.gaps):
                prompts = [f"上次分析提到「{report.gaps.strip()}」。你能补充哪些情况？"]

    def add(source: Literal["report", "material", "case"], prompt: str, *, repeat: bool = False) -> None:
        if prompt in seen and not repeat:
            return
        seen.add(prompt)
        # 问题内容和报告版本一起参与校验，避免清单改名或报告替换后回答错题。
        version = result.report_id if source == "report" else ""
        identity = f"{matter_id}:{source}:{version}:{prompt}"
        key = ("progress" if repeat else source) + ":" + hashlib.sha256(identity.encode()).hexdigest()
        result.questions.append(FollowUpQuestion(key=key, source=source, prompt=prompt))

    for prompt in prompts:
        add("report", prompt)
    meta = matter.get("meta") or {}
    for _, material in pending_items(meta, "materials", ChecklistItem):
        add("material", f"关于「{material.label.strip()}」，目前能提供哪些记录？还有哪些部分需要补充？")
    if not isinstance(meta.get("claims"), str) or not meta["claims"].strip():
        add("case", "你希望对方怎样处理这件事？")
    summary = str(meta.get("summary") or "")
    pay = wage_gap.extract(summary) if matter["cause"] == "劳动用工" else {}
    if pay.get("claim"):
        if not pay.get("pay_reason"):
            add("case", "工资条或单位回复里怎么解释这笔差额？")
        elif not re.search(r"计薪周期|计薪起止|出勤天数", summary):
            add("case", "这次工资对应哪段时间，实际出勤多少天？")
    elif matter["cause"] == "劳动用工" and re.search(r"社保缴费|缴费记录|社会保险费|(?:交|缴|买|上)社保", summary):
        if not re.search(r"断缴|漏缴|缴费记录|查不到|没查到|没查过|少缴|停缴", summary):
            add("case", "在这家单位的缴费记录中，哪些月份还需要核对？")
        elif not re.search(r"单位回复|单位说|公司说|公司回复|未回复|不回复|没有回复", summary):
            add("case", "单位对参保或缴费情况怎么回复的？")
    else:
        add("case", _FOCUS.get(matter["cause"], "争议发生在什么时候，双方各自的说法是什么？"))
    add("case", _PROGRESS, repeat=True)
    return result


def save(user_id: int, matter_id: int, body: FollowUpRequest) -> dict:
    # 同一进程的并发提交需要先看到上一次保存的回答。问题正文只从服务端重建。
    with _answer_lock:
        current = questions(user_id, matter_id)
        if current.closed:
            raise AppError("案件已关闭，请重新开启后再补充", 409)
        selected = next((q for q in current.questions if q.key == body.key), None)
        if selected is None:
            raise AppError("问题已回答或已变化，请刷新后重新核对", 409)
        row = matters.add_artifact(
            user_id, matter_id, kind="followup", title="案件补充问答",
            payload={**selected.model_dump(), "answer": body.answer},
        )
        if not row:
            raise AppError("案件状态已变化，请刷新后重新核对", 409)
        return row
