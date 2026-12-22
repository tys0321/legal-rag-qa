"""使用本地 fastembed 模型。查询不下载模型，缓存不完整时跳过稠密通道。"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.config import PROJECT_ROOT, settings

# 固定到仓库 data/models（Compose 挂载 /app/data，可持久化）
FASTEMBED_CACHE = PROJECT_ROOT / "data" / "models"


# fastembed 实际从 Qdrant 的 ONNX 仓库拉模型，缓存目录名与配置名不同
_HF_CACHE_REPO = {
    "BAAI/bge-small-zh-v1.5": "Qdrant/bge-small-zh-v1.5",
}


def _cache_repo(model_name: str) -> str:
    return _HF_CACHE_REPO.get(model_name, model_name)


def _hf_cache_dir_name(repo_id: str) -> str:
    """HuggingFace hub 风格缓存目录名。"""
    return "models--" + repo_id.replace("/", "--")


def _snapshot(model_name: str) -> Path | None:
    """使用当前 revision，避免把孤立的 blob 或无法读取的跨平台链接当成可用模型。"""
    directory = _hf_cache_dir_name(_cache_repo(model_name))
    root = FASTEMBED_CACHE / directory
    paths = []
    try:
        revision = (root / "refs" / "main").read_text(encoding="utf-8").strip()
    except OSError:
        revision = ""
    if re.fullmatch(r"[a-fA-F0-9]{40}", revision):
        paths.append(root / "snapshots" / revision)
        if os.name == "nt":
            paths.append(FASTEMBED_CACHE / "windows" / directory / revision)
    # 旧版 fastembed 没有 refs，仍须通过下面的完整性检查。
    legacy = FASTEMBED_CACHE / f"fast-{model_name.rsplit('/', 1)[-1].lower()}"
    paths.extend(f.parent for f in legacy.rglob("model_optimized.onnx"))
    for path in paths:
        try:
            if not any(f.stat().st_size > 1_000_000 for f in path.glob("*.onnx")):
                continue
            for name in ("config.json", "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json"):
                with (path / name).open("rb") as f:
                    if not f.read(1):
                        raise ValueError("empty model file")
            return path
        except (OSError, ValueError):
            continue
    return None


def is_embedder_ready() -> bool:
    return _snapshot(settings.embedding_model) is not None


@lru_cache(maxsize=1)
def get_embedder() -> Any:
    """按需加载，指定已验证的本地目录，不修改整个进程的下载配置。"""
    path = _snapshot(settings.embedding_model)
    if path is None:
        raise RuntimeError("本地嵌入模型未就绪，请检查 data/models 中的模型快照。")
    from fastembed import TextEmbedding

    return TextEmbedding(model_name=settings.embedding_model, cache_dir=str(FASTEMBED_CACHE),
                         specific_model_path=str(path), local_files_only=True)


def embed_texts(texts: list[str], batch_size: int = 64) -> list[list[float]]:
    """批量计算文本向量。"""
    if not texts:
        return []
    embedder = get_embedder()
    vectors: list[list[float]] = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        for emb in embedder.embed(batch):
            vectors.append(emb.tolist())
    return vectors


def embed_query(text: str) -> list[float]:
    """计算单个查询向量。"""
    return embed_texts([text])[0]


def embedding_dim() -> int:
    """从实际输出读取维度，避免依赖 ONNX 会话的内部属性。"""
    return len(embed_query("维度检测"))
