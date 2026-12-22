"""将 data/kb/eval_core 小批量入库（演示用核心法规）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import PROJECT_ROOT, settings  # noqa: E402
from app.services.embeddings import is_embedder_ready  # noqa: E402
from app.services.ingest import ingest_documents  # noqa: E402
from app.repositories.vector_store import get_store  # noqa: E402


def main() -> None:
    kb = PROJECT_ROOT / "data" / "kb" / "eval_core"
    if not kb.exists():
        raise SystemExit(f"missing kb: {kb}")
    if not is_embedder_ready():
        raise SystemExit("本地嵌入模型未就绪，请按 docs/DEPLOY.md 检查 data/models 中的快照。")
    print("kb=", kb)
    print("vector_backend=", settings.vector_backend)
    result = ingest_documents(kb)
    print("ingest=", result)
    print("stats=", get_store().stats())
    if result["parsed_fail"] or not (result["chunks_added"] + result["chunks_skipped"]):
        raise SystemExit("入库存在失败或未发现可索引的片段，请检查上述统计。")


if __name__ == "__main__":
    main()
