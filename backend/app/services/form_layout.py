"""个人文书按配置生成段落。先解析版式再插值，填写内容不参与排版指令。"""
from __future__ import annotations

import re

_SLOT = re.compile(r"\{\{(\w+)\}\}")
MISSING = "【待填写】"


def _blank(key: str, template_id: str) -> str:
    if key.endswith(("date", "birth", "deadline")):
        return "____年__月__日"
    if key.endswith("gender"):
        return "性别____"
    if key.endswith("nation"):
        return "民族____"
    if key == "copies":
        return "____"
    if key.endswith(("phone", "_id", "credit")):
        return "________________"
    if key == "respondent_name" and template_id == "labor_arbitration":
        return "_" * 36
    if key.endswith(("address", "hukou", "mail")) or key in (
        "original_contract", "agent", "commission", "case_info", "work_unit", "defendant_job",
    ):
        return "_" * 36
    if key in ("court", "recipient", "case_no", "merchant", "balance", "agent_firm", "defendant_name", "cause"):
        return "_" * 22
    return "____________"


def paragraphs(template: dict, values: dict[str, str] | None = None) -> list[tuple[str, str]]:
    blank = values is None
    slots = {}
    for field in template["fields"]:
        key = field["key"]
        if values is None:
            slots[key] = _blank(key, template["id"])
        else:
            slots[key] = values.get(key) or (MISSING if field["required"] else "")
    result = [("title", template["name"])]
    for row in template["layout"]:
        if isinstance(row, dict) and "section" in row:
            value = slots[row["field"]]
            if value:
                result.append(("h3", row["section"] + "："))
                lines = ["_" * 60] * row["lines"] if blank else value.split("\n")
                result.extend(("p", line) for line in lines)
            continue
        sign = isinstance(row, dict)
        parts = []
        for phrase in (row["sign"] if sign else row).split("|"):
            if all(slots[k] for k in _SLOT.findall(phrase)):
                parts.append(_SLOT.sub(lambda m: slots[m[1]], phrase))
        if parts:
            result.append(("sign" if sign else "p", "".join(parts).strip()))
    return result


def draft_markdown(blocks: list[tuple[str, str]], stamp: str, disclaimer: str) -> str:
    lines = ["# " + blocks[0][1], "> " + stamp]
    for kind, text in blocks[1:]:
        if kind == "h3":
            text = "**" + text + "**"
        elif kind == "p" and re.match(r"^[\u4e00-\u9fff]{2,10}：", text):
            label, rest = text.split("：", 1)
            text = f"**{label}**：{rest}"
        lines.append(text)
    return "\n\n".join([*lines, "---", disclaimer]) + "\n"
