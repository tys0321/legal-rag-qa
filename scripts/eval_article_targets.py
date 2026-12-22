"""离线核对目标法名和条号在索引、前六条检索结果及采集来源中的位置。"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = ROOT / "configs"
sys.path.insert(0, str(ROOT / "backend"))

from app.services.citation_verify import ARTICLE_REFERENCE_RE, article_key, article_label


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def by_id(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("期望非空记录数组")
    result = {}
    for row in rows:
        key = row.get("id") if isinstance(row, dict) else None
        if not isinstance(key, str) or not key.strip() or key in result:
            raise ValueError("缺少题号或题号重复")
        result[key] = row
    return result


def title_key(title: str) -> str:
    return re.sub(r"[\s《》]", "", title).removeprefix("中华人民共和国")


def target_keys(pairs):
    if not isinstance(pairs, list) or not pairs:
        raise ValueError("每道题至少需要一个目标法名和条号")
    keys = set()
    for pair in pairs:
        if (not isinstance(pair, list) or len(pair) != 2
                or not all(isinstance(part, str) for part in pair)):
            raise ValueError("条文目标应为法名和条号组成的二元数组")
        title, label = title_key(pair[0]), pair[1].strip()
        number = article_key(label)
        if not title or not ARTICLE_REFERENCE_RE.fullmatch(label) or not number or number[1] != "条":
            raise ValueError("目标法名或条号无效")
        keys.add((title, number))
    return keys


def location(hit):
    # 旧切片的条号后缀可能只保留在正文开头。不能把交叉引用算作条文标题。
    title = title_key(hit.get("title") or "")
    heading = ARTICLE_REFERENCE_RE.match(article_label(hit))
    return title, heading[0] if heading else ""


def first_rank(locations, targets):
    return next((i for i, (law, label) in enumerate(locations, 1)
                 if (law, article_key(label)) in targets), None)


def evaluate(store, targets, questions, answers=None):
    """store 已由 get_store 加载。索引覆盖只从元数据计算，不把词面兜底当作入库。"""
    catalog = by_id(questions)
    expected = {key: target_keys(row.get("targets")) for key, row in by_id(targets).items()}
    captured = by_id(answers) if answers is not None else {}
    if not expected.keys() <= catalog.keys():
        raise ValueError("目标题号未在题库中找到")
    if answers is not None and not expected.keys() & captured.keys():
        raise ValueError("采集结果与目标没有共同题号")

    # doc_list 只有文档级信息，按片段标签读取当前版本的只读元数据引用。
    metas = store._metas
    if not metas:
        raise ValueError("索引为空，请检查 VECTOR_STORE_DIR")
    corpus = {(law, article_key(label)) for law, label in map(location, metas) if label}
    results = []
    for key, wanted in expected.items():
        question = catalog[key].get("question")
        if not isinstance(question, str) or not question.strip():
            raise ValueError("题库缺少问题")
        hits = store.search(question, top_k=6, min_score=0.0)[:6]
        top = list(map(location, hits))
        channels = {tag for hit in hits for tag in (hit.get("match") or "").split("+")}
        item = {
            "id": key,
            "covered": not corpus.isdisjoint(wanted),
            "rank": first_rank(top, wanted),
            "top6": top,
            "vector": "vector" in channels,
            "fallback": "lexical" in channels,
        }
        if key in captured:
            answer = captured[key]
            sources = answer.get("sources")
            if (answer.get("question") != question or not isinstance(sources, list)
                    or not all(isinstance(src, dict) and src.get("title") for src in sources)):
                raise ValueError("采集题干不一致或来源格式错误")
            item["answer_rank"] = first_rank(map(location, sources), wanted)
        results.append(item)

    if store._metas is not metas:
        raise ValueError("评测期间索引发生了切换，请重试")
    summary = {
        "total": len(results),
        "covered": sum(r["covered"] for r in results),
        **{f"top{k}": sum(r["rank"] is not None and r["rank"] <= k for r in results)
           for k in (1, 3, 6)},
        "vector_hit_queries": sum(r["vector"] for r in results),
        "fallback_count": sum(r["fallback"] for r in results),
        "answer_total": sum("answer_rank" in r for r in results),
        "answer_hits": sum(r.get("answer_rank") is not None for r in results),
    }
    return {
        "summary": summary,
        "items": results,
        "note": ("按题计算，任一目标法名和条号同时匹配即命中。covered 仅查索引，top1/3/6 包含词面兜底。"
                 "rank 从 1 开始，未命中为空。answer_rank 为采集来源中的位置，仅统计相交题号。"
                 "未评估版本效力、引用语义或结论正确性。"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--targets", type=Path, default=CONFIGS / "article_targets.json")
    selection.add_argument("--paraphrases", action="store_true", help="单独评测口语改写题")
    selection.add_argument("--holdout", action="store_true", help="单独评测独立模拟题")
    selection.add_argument("--independent", action="store_true", help="单独评测 P6 新模拟题")
    parser.add_argument("--answers", nargs="+", type=Path, help="一组或多组不同题号的 capture 输出")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("输出文件已存在")

    os.environ.update(HF_HUB_OFFLINE="1", RERANK_MODE="heuristic", DEEPSEEK_API_KEY="")
    from app.repositories.vector_store import get_store

    try:
        if args.independent:
            targets = questions = load(CONFIGS / "article_independent.json")
        elif args.paraphrases or args.holdout:
            name = "article_holdout.json" if args.holdout else "article_paraphrases.json"
            targets = questions = load(CONFIGS / name)
        else:
            targets = load(args.targets)
            questions = load(CONFIGS / "eval_set_7scenes.json")["items"] + load(CONFIGS / "answer_review_questions.json")
        answers = [row for path in args.answers for row in load(path)] if args.answers else None
        report = evaluate(get_store(), targets, questions, answers)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as output:
            json.dump(report, output, ensure_ascii=False, indent=2)
    except (ValueError, TypeError, OSError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps(report["summary"]))


if __name__ == "__main__":
    main()
