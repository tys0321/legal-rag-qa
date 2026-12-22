"""Full library read-only retrieval and local Ollama answer test, using simulated questions."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import time
from unittest.mock import patch

os.environ.update(HF_HUB_OFFLINE="1", RERANK_MODE="heuristic")
from eval_article_targets import CONFIGS, first_rank, load, location, target_keys
from review_answers import local_generator
from app.core.config import settings
from app.services import rag
from app.services.effective import answer_sources
from app.services.library_search import supplement


def samples():
    common = {q["id"]: q["question"] for q in load(CONFIGS / "eval_set_7scenes.json")["items"]}
    for family in ("independent", "targets", "paraphrases", "holdout"):
        for row in load(CONFIGS / f"article_{family}.json"):
            yield family, row["id"], row.get("question") or common[row["id"]], row["targets"]
    for row in load(CONFIGS / "library_questions.json"):
        yield row["group"], row["id"], row["question"], row["targets"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--ollama", help="Also generate answers using an installed local model")
    parser.add_argument("--groups", nargs="+")
    args = parser.parse_args()
    if not settings.library_db or not settings.library_db.is_file():
        parser.error("Set LAW_LIBRARY_DB, KB_SOURCE_DIR and VECTOR_STORE_DIR first")
    settings.critic_enabled = False
    store = rag.get_store()
    generate = local_generator(args.ollama) if args.ollama else None
    results = Counter()
    with args.out.open("x", encoding="utf8") as stream:
        for family, key, question, targets in samples():
            if args.groups and family not in args.groups:
                continue
            wanted = target_keys(targets)
            start = time.perf_counter()
            hits, _ = store.search_with_cases(question, top_k=settings.retrieve_top_k,
                min_score=settings.min_score, case_k=settings.related_cases_top_k)
            hits = rag.requested_excerpts(question, answer_sources(hits))
            hits = rag.requested_excerpts(question, answer_sources(
                supplement(question, hits, settings.retrieve_top_k, consultation=True)))
            elapsed = round(1000 * (time.perf_counter() - start))
            top = list(map(location, hits))
            rank = first_rank(top, wanted)
            row = dict(group=family, id=key, question=question, targets=targets, top=top,
                       rank=rank, search_ms=elapsed)
            if generate:
                errors = []
                calls = []

                def chat(messages, temperature, max_tokens, **kwargs):
                    calls.append(True)
                    try:
                        return generate(messages, temperature, max_tokens)
                    except Exception as exc:
                        errors.append(type(exc).__name__)
                        raise

                with patch.object(rag, "chat", chat):
                    start = time.perf_counter()
                    if rag.route_query(question) != "slow":
                        raise ValueError(f"{key} bypassed legal retrieval")
                    result = rag.answer(question)
                sources = list(map(location, result.sources))
                row.update(model=args.ollama if calls else None, route=result.routed_reason, answer=result.answer,
                           cited=first_rank(sources, wanted), sources=sources, errors=errors,
                           verified=[bool(s.get("effective_id")) for s in result.sources],
                           answer_ms=round(1000 * (time.perf_counter() - start)))
            results[family] += 1
            print(json.dumps(row, ensure_ascii=False), file=stream, flush=True)
            print(key, rank, row.get("route", ""), row.get("cited", ""), flush=True)
    print(results)


if __name__ == "__main__":
    main()
