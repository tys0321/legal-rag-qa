"""按一份本地索引快照构建的 BM25 检索器。"""
from __future__ import annotations

from array import array
from collections import Counter, defaultdict
import math
import re

import numpy as np

from app.services.legal_topics import topics

_TOKEN_RE = re.compile(
    r"第[一二三四五六七八九十百千0-9]+[条款章节编]|[\u4e00-\u9fff]{2,}|[A-Za-z0-9]{2,}"
)


def tokenize(text: str) -> list[str]:
    text = (text or "").lower()
    # 保留完整片段和条号，再用相邻双字匹配连续中文里的短查询。
    tokens = _TOKEN_RE.findall(text)
    for run in re.findall(r"[\u4e00-\u9fff]{3,}", text):
        tokens.extend(run[i:i + 2] for i in range(len(run) - 1))
    return tokens or re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", text)


class Bm25Index:
    """与 VectorStore 元数据同步的 BM25 索引。"""

    def __init__(self, ids: list[str], metas: list[dict]) -> None:
        self._ids = tuple(ids)
        self._metas = tuple(metas)
        # 每个词只保存命中的 (片段下标, 词频)。逐块分词，避免驻留整个分词语料。
        postings = defaultdict(lambda: array("I"))
        self._phrases: set[str] = set()
        lengths = np.empty(len(metas), dtype=np.float64)
        for i, m in enumerate(metas):
            tokens = tokenize(f"{m.get('title', '')} {m.get('article', '')} {m.get('text', '')}")
            terms = topics(m.get("title", ""), m.get("article", ""), m.get("text", ""))
            if terms:
                tokens.extend(tokenize(" ".join(terms)))
                self._phrases.update(t for t in terms if len(t) > 2)
            lengths[i] = len(tokens)
            for term, count in Counter(tokens).items():
                postings[term].extend((i, count))

        self._terms: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        if not postings:
            return
        # 与 rank_bm25.BM25Okapi 默认参数和负 IDF 修正保持一致。
        k1, b, epsilon = 1.5, 0.75, 0.25
        size = len(metas)
        idf = {}
        for term, pairs in postings.items():
            frequency = len(pairs) // 2
            idf[term] = math.log(size - frequency + 0.5) - math.log(frequency + 0.5)
        floor = epsilon * sum(idf.values()) / len(idf)
        norm = k1 * (1 - b + b * lengths / lengths.mean())
        for term, value in idf.items():
            pairs = np.frombuffer(postings.pop(term), dtype=np.uint32).reshape(-1, 2)
            indices, freq = pairs[:, 0].copy(), pairs[:, 1]
            weight = floor if value < 0 else value
            self._terms[term] = indices, weight * (freq * (k1 + 1) / (freq + norm[indices]))

    def search(self, query: str, top_k: int = 20) -> list[dict]:
        if not self._terms or top_k <= 0:
            return []
        scores = np.zeros(len(self._ids))
        tokens = tokenize(query)
        # 连续中文通常只拆成双字词，另纳入问句中完整出现的受控主题词。
        tokens.extend(sorted(t for t in self._phrases if t in query and t not in tokens))
        for term in tokens:
            if posting := self._terms.get(term):
                indices, weights = posting
                scores[indices] += weights
        positive = np.flatnonzero(scores > 0)
        # 同分时保持原入库顺序，避免改动候选集合。
        order = positive[np.argsort(-scores[positive], kind="stable")[:top_k]]
        out: list[dict] = []
        for i in order:
            sc = float(scores[i])
            m = self._metas[i]
            out.append(
                {
                    "id": self._ids[i],
                    "doc_id": m["doc_id"],
                    "title": m["title"],
                    "category": m["category"],
                    "article": m.get("article", ""),
                    "page": m.get("page", 0),
                    "text": m.get("text", ""),
                    "score": round(sc, 4),
                    "match": "bm25",
                    "effective_status": m.get("effective_status", ""),
                    "effective_detail": m.get("effective_detail", ""),
                    "bian": m.get("bian", ""),
                    "chapter": m.get("chapter", ""),
                    "section": m.get("section", ""),
                }
            )
        return out
