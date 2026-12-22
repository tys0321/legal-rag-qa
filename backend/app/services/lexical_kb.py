"""向量库为空时的词面检索兜底。只扫描配置的资料目录。"""
from __future__ import annotations

import re
from pathlib import Path

from app.core.config import settings
from app.services.legal_topics import topics
from app.services.effective import PENDING_DETAIL, PENDING_STATUS

_CACHE: tuple[tuple[Path, ...], list[dict]] | None = None
_ARTICLE = r"第[一二三四五六七八九十百千零〇两\d]+条(?:之[一二三四五六七八九十百千零〇两\d]+)?"


def _kb_roots() -> list[Path]:
    """严格使用配置目录。默认目录包含演示资料，独立选编不能混入演示材料。"""
    root = settings.kb_source_dir
    return [root.resolve()] if root.is_dir() else []


def _ngrams(text: str) -> set[str]:
    chars = re.findall(r"[\u4e00-\u9fff]", text)
    toks: set[str] = set()
    for n in (2, 3, 4):
        for i in range(0, max(0, len(chars) - n + 1)):
            toks.add("".join(chars[i : i + n]))
    return toks


def load_docs(force: bool = False) -> list[dict]:
    global _CACHE
    roots = tuple(_kb_roots())
    cached = _CACHE
    if cached is not None and roots == cached[0] and not force:
        return cached[1]
    docs: list[dict] = []
    for root in roots:
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in {".md", ".txt", ".markdown"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            title = path.stem
            folder = path.relative_to(root).parts[0]
            category = folder if folder in {"法律", "行政法规", "司法解释"} else "法律"
            m = re.search(r"^#\s+(.+)$", text, re.M)
            if m:
                title = m.group(1).strip()
            # 只对行首条号切分，避免将正文中的交叉引用当作独立条文。
            parts = re.split(rf"(?=^[ \t]*{_ARTICLE})", text, flags=re.M)
            if len(parts) <= 1:
                docs.append(
                    {
                        "id": f"lex:{path.name}:0",
                        "doc_id": path.stem,
                        "title": title,
                        "category": category,
                        "article": "",
                        "page": 0,
                        "text": text[:1200],
                        "score": 0.0,
                        "match": "lexical",
                        "effective_status": PENDING_STATUS,
                        "effective_detail": PENDING_DETAIL,
                    }
                )
                continue
            for i, part in enumerate(parts):
                part = part.strip()
                if len(part) < 8:
                    continue
                am = re.match(rf"({_ARTICLE})", part)
                article = am.group(1) if am else ""
                docs.append(
                    {
                        "id": f"lex:{path.name}:{i}",
                        "doc_id": path.stem,
                        "title": title,
                        "category": category,
                        "article": article,
                        "page": 0,
                        "text": part[:1200],
                        "score": 0.0,
                        "match": "lexical",
                        "effective_status": PENDING_STATUS,
                        "effective_detail": PENDING_DETAIL,
                    }
                )
    _CACHE = roots, docs
    return docs


def lexical_search(query: str, top_k: int = 8) -> list[dict]:
    docs = load_docs()
    if not docs:
        return []
    toks = _ngrams(query)
    scored: list[tuple[float, dict]] = []
    for d in docs:
        blob = d["title"] + "\n" + d["text"]
        terms = topics(d["title"], d.get("article", ""), d["text"])
        score = float(sum(len(term) for term in terms if term in query))
        for tok in toks:
            if tok in d["title"]:
                score += 4
            elif tok in (d.get("article") or ""):
                score += 3
            elif tok in blob:
                score += 1
        if score > 0:
            item = dict(d)
            item["score"] = round(score, 2)
            scored.append((score, item))
    scored.sort(key=lambda x: (-x[0], x[1]["title"]))
    return [x for _, x in scored[:top_k]]
