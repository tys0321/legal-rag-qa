"""离线测量检索服务层。使用重复的演示切片，结果不用于判断回答质量。"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def peak_mib():
    if sys.platform == "win32":
        import ctypes as c
        from ctypes import wintypes as w

        class Counters(c.Structure):
            _fields_ = [("cb", w.DWORD), ("faults", w.DWORD), ("peak", c.c_size_t),
                        ("remaining", c.c_size_t * 7)]

        info = Counters()
        info.cb = c.sizeof(info)
        if not c.windll.psapi.GetProcessMemoryInfo(w.HANDLE(-1), c.byref(info), info.cb):
            raise c.WinError()
        return round(info.peak / 2**20, 1)
    import resource
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (2**20 if sys.platform == "darwin" else 1024), 1)


def populate(store, size):
    from app.services.chunker import parse_document, chunk_document
    from app.services.embeddings import embed_texts
    from app.core.config import settings

    kb = ROOT / "data" / "kb" / "eval_core"
    settings.kb_source_dir = kb
    seed = [chunk for path in sorted(kb.glob("*.md")) for chunk in chunk_document(parse_document(path, kb))]
    if not seed:
        raise ValueError("缺少演示语料")
    # 组合连续的短摘录，让文档词频统计接近较长片段。相同内容只嵌入一次。
    texts = ["\n".join(seed[(i + j) % len(seed)].text for j in range(4)) for i in range(len(seed))]
    vectors = embed_texts(texts)
    chunks = [replace(seed[i % len(seed)], text=texts[i % len(seed)],
                      doc_id=f"mock-{i // 70}", chunk_index=i % 70) for i in range(size)]
    start = perf_counter()
    count = store.add_chunks(chunks, [vectors[i % len(seed)] for i in range(size)])
    return {"chunks": count, "templates": len(seed), "dimension": len(vectors[0]),
            "mean_chars": round(sum(map(len, texts)) / len(texts)), "commit_sec": round(perf_counter() - start, 3)}


def measure(store, queries, workers):
    import numpy as np

    def one(query):
        start = perf_counter()
        hits = store.search(query, top_k=4, min_score=0.3)
        ms = (perf_counter() - start) * 1000
        if not hits or any(h["match"] == "lexical" for h in hits):
            raise ValueError("出现空结果或词面回退，终止性能比较")
        return ms, [(h["id"], h["match"], h["score"]) for h in hits]

    with ThreadPoolExecutor(max_workers=workers) as executor:
        start = perf_counter()
        results = list(executor.map(one, queries))
        elapsed = perf_counter() - start
    times, hits = zip(*results)
    n = len(times)
    digest = hashlib.sha256(json.dumps(hits).encode()).hexdigest()
    return {"workers": workers, "queries": n, "p50_ms": round(float(np.percentile(times, 50)), 2),
            "p95_ms": round(float(np.percentile(times, 95)), 2), "qps": round(n / elapsed, 2),
            "peak_process_mib": peak_mib(), "results_sha256": digest,
            "vector_queries": sum(any("vector" in tag for _, tag, _ in group) for group in hits)}


def check_baseline(report, baseline):
    for key in ("chunks", "templates", "dimension", "mean_chars"):
        if report[key] != baseline[key]:
            raise ValueError(f"基线语料参数不一致 {key}")
    for run in report["runs"]:
        if run["vector_queries"] != run["queries"]:
            raise ValueError("未达到每题至少一次向量命中")
        if not any(old["queries"] == run["queries"] and old["results_sha256"] == run["results_sha256"]
                   for old in baseline["runs"]):
            raise ValueError(f"查询数量或返回结果发生变化，需复核 {run['workers']} 并发")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chunks", type=int, default=26371)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--workers", type=int, nargs="+", default=[1, 4])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, help="对比语料参数、查询数量与有序结果摘要")
    args = parser.parse_args()
    if min(args.chunks, args.rounds, *args.workers) < 1 or args.out.exists():
        parser.error("需要正整数和未使用过的输出路径")
    os.environ.update(RERANK_MODE="heuristic", HF_HUB_OFFLINE="1", DEEPSEEK_API_KEY="")
    from app.repositories.vector_store import VectorStore

    items = json.loads((ROOT / "configs/eval_set_7scenes.json").read_text(encoding="utf-8"))["items"]
    queries = [item["question"] for item in items]
    with TemporaryDirectory(prefix="legal-benchmark-") as temp:
        store = VectorStore(Path(temp))
        report = populate(store, args.chunks)
        start = perf_counter()
        store.search(queries[0], top_k=4, min_score=0.3)
        report["first_search_sec"] = round(perf_counter() - start, 3)
        print(report, flush=True)
        report["runs"] = []
        for workers in args.workers:
            stats = measure(store, queries * args.rounds, workers)
            report["runs"].append(stats)
            print(stats, flush=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as output:
        json.dump(report, output, ensure_ascii=False, indent=2)
    if args.baseline:
        try:
            check_baseline(report, json.loads(args.baseline.read_text(encoding="utf-8-sig")))
        except (OSError, KeyError, ValueError) as exc:
            parser.error(str(exc))
        print("返回结果与基线一致")


if __name__ == "__main__":
    main()
