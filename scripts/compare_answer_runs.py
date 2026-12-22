"""离线对比两轮 capture 输出。只统计返回状态与问题代码，引用正确性仍需人工复核。"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re

if __package__:
    from .review_answers import load, packet, required, save
else:
    from review_answers import load, packet, required, save


REFUSALS = {
    "slow:unverified": "unverified",
    "slow:insufficient": "insufficient",
    "slow:no_hit": "no_hit",
}
STATES = ("cited", *REFUSALS.values(), "invalid_citations", "other")


def state(route, case):
    refs = [n for sentence in case["sentences"] for n in sentence["refs"]]
    count = len(case["sources"])
    if refs or count:
        if route in REFUSALS or not refs or any(not 1 <= n <= count for n in refs):
            return "invalid_citations"
        return "cited"
    return REFUSALS.get(route, "other")


def index(samples):
    # 与盲审页共用题号唯一性、来源字段和引用编号解析规则。
    cases = packet(samples)["cases"]
    rows = {}
    for sample, case in zip(samples, cases):
        key = required(sample, "id")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", key):
            raise ValueError("题号只能使用字母、数字、下划线和连字符")
        issues = sample.get("issues")
        if not isinstance(issues, list) or not all(isinstance(code, str) for code in issues):
            raise ValueError("缺少有效的问题代码数组")
        # 诊断中可能含模型自由文本或异常详情，不能原样输出。
        codes = {code if re.fullmatch(r"[a-z][a-z0-9_]{0,63}", code) else "other_issue"
                 for code in issues}
        rows[key] = {
            "identity": (case["question"], required(sample, "scene"), required(sample, "model")),
            "state": state(required(sample, "route"), case),
            "issues": sorted(codes),
            "answer": sample["answer"],
            "sources": case["sources"],
        }
    if len({row["identity"][2] for row in rows.values()}) != 1:
        raise ValueError("同一批次含多个模型")
    return rows


def summary(rows):
    states = Counter(row["state"] for row in rows.values())
    issues = Counter(code for row in rows.values() for code in row["issues"])
    return {"states": {s: states[s] for s in STATES}, "issues": dict(sorted(issues.items()))}


def compare(before, after):
    old, new = index(before), index(after)
    if old.keys() != new.keys():
        raise ValueError("两轮题号集合不同")
    changes = []
    for key in sorted(old):
        a, b = old[key], new[key]
        if a["identity"] != b["identity"]:
            raise ValueError(f"{key} 的题目、场景或模型不同")
        if a != b:
            changes.append({
                "id": key, "before": a["state"], "after": b["state"],
                "issues_before": a["issues"], "issues_after": b["issues"],
                "answer_changed": a["answer"] != b["answer"],
                "sources_changed": a["sources"] != b["sources"],
            })
    return {
        "note": "cited 仅表示带引用返回且编号范围有效。问题代码按题去重。引用正确性和拒答合理性仍需人工复核。",
        "samples": len(old), "before": summary(old), "after": summary(new), "changes": changes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("before", "after", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        if any(p.name.endswith(".partial.json") for p in (args.before, args.after)):
            raise ValueError("请使用两轮完整的采集文件")
        report = compare(load(args.before), load(args.after))
        save(args.out, report)
    except (ValueError, OSError, AttributeError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps({k: report[k] for k in ("note", "samples", "before", "after")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
