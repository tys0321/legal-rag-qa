"""检索质量评测：对七场景 35 题跑真实混合检索链路，统计法规命中与条级命中。

与 `run_eval_citations.py` 的区别：
- 那个测「知识库里有没有这部法」（词面扫描 16 部种子集，测覆盖度）；
- 这个测「检索链路能不能把正确的条文排进 Top-K」（走 hybrid_search，测排序质量）。

用法（项目根目录）：
    python scripts/run_eval_retrieval.py
    python scripts/run_eval_retrieval.py --top-k 6
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.services.hybrid_retrieve import hybrid_search  # noqa: E402


def _law_matched(title: str, expected_laws: list[str]) -> bool:
    return any(e and e in (title or "") for e in expected_laws)


def evaluate(top_k: int) -> dict:
    cfg = json.loads((ROOT / "configs" / "eval_set_7scenes.json").read_text(encoding="utf-8"))
    items = cfg["items"]

    rows = []
    for it in items:
        try:
            hits = hybrid_search(it["question"], top_k=top_k)
        except Exception as exc:  # noqa: BLE001 — 单题失败不应中断整轮
            rows.append({**it, "error": str(exc), "law_rank": None, "article_rank": None, "top1": ""})
            continue

        law_rank = None
        article_rank = None
        for rank, h in enumerate(hits, start=1):
            if not _law_matched(h.get("title", ""), it["expected_laws"]):
                continue
            if law_rank is None:
                law_rank = rank
            arts = it.get("expected_articles") or []
            if arts and any(a and a in (h.get("text") or "") for a in arts) and article_rank is None:
                article_rank = rank

        rows.append({
            "id": it["id"],
            "scene": it["scene"],
            "question": it["question"],
            "expected_laws": it["expected_laws"],
            "expected_articles": it.get("expected_articles") or [],
            "law_rank": law_rank,
            "article_rank": article_rank,
            "top1": (hits[0].get("title", "") + " " + (hits[0].get("article") or "")) if hits else "（无结果）",
        })

    return {"top_k": top_k, "rows": rows, "generated_at": datetime.now(timezone.utc).isoformat()}


def summarize(result: dict) -> str:
    rows = result["rows"]
    total = len(rows)
    scored = [r for r in rows if not r.get("error")]

    law_hit = sum(1 for r in scored if r["law_rank"])
    art_pool = [r for r in scored if r["expected_articles"]]
    art_hit = sum(1 for r in art_pool if r["article_rank"])
    art_mrr = sum((1.0 / r["article_rank"]) if r["article_rank"] else 0.0 for r in art_pool) / max(1, len(art_pool))

    lines = [f"# 检索质量评测（Top-{result['top_k']}，混合检索链路）", ""]
    lines.append(f"- 用例总数：**{total}**（7 场景 × 5 题）")
    lines.append(f"- 参与评测：**{len(scored)}**（失败 {total - len(scored)}）")
    lines.append(f"- 法规命中：**{law_hit}/{len(scored)} = {law_hit / max(1, len(scored)):.1%}**")
    lines.append(f"- 条级命中：**{art_hit}/{len(art_pool)} = {art_hit / max(1, len(art_pool)):.1%}**"
                 f"（{len(scored) - len(art_pool)} 题无唯一主条文，不计入）")
    lines.append(f"- 条级 MRR：**{art_mrr:.3f}**")

    by_scene = defaultdict(list)
    for r in scored:
        by_scene[r["scene"]].append(r)
    lines += ["", "| 场景 | 法规命中 | 条级命中 |", "|---|---|---|"]
    for scene, rs in by_scene.items():
        lh = sum(1 for r in rs if r["law_rank"])
        pool = [r for r in rs if r["expected_articles"]]
        ah = sum(1 for r in pool if r["article_rank"])
        lines.append(f"| {scene} | {lh}/{len(rs)} | {ah}/{len(pool) if pool else 0} |")

    missed = [r for r in art_pool if not r["article_rank"]]
    if missed:
        lines += ["", "## 条级未命中", "", "| ID | 问题 | 期望条文 | 实际 Top-1 |", "|---|---|---|---|"]
        for r in missed:
            lines.append(f"| {r['id']} | {r['question']} | {'/'.join(r['expected_articles'])} | {r['top1']} |")

    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--top-k", type=int, default=4, help="生产默认 RETRIEVE_TOP_K=4")
    ap.add_argument("--out", default="data/logs/eval_retrieval_report.json")
    args = ap.parse_args()

    result = evaluate(args.top_k)
    report = summarize(result)
    print(report)

    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    result["summary_md"] = report
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nreport -> {out}")


if __name__ == "__main__":
    main()
