"""本地检索存储。向量和元数据持久化到磁盘，BM25 只在查询时构建。"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from contextlib import contextmanager
from zipfile import ZipFile
from pathlib import Path

import numpy as np

from app.core.config import settings
from app.repositories.index_files import FILES, MANIFEST, IndexFiles
from app.services.bm25_index import Bm25Index
from app.services.citation_verify import ARTICLE_REFERENCE_RE, article_key, article_label
from app.services.embeddings import embed_query, embed_texts
from app.services.effective import normalize_hit


_CN_DIGITS = "零一二三四五六七八九"

# 效力状态优先级（值越小越优先）：现行有效 > 已修订 > 部分失效 > 已废止 > 未知
_STATUS_PRIORITY = {"现行有效": 0, "已修订": 1, "部分失效": 2, "已废止": 3}


def _status_sort_key(doc: dict) -> tuple:
    """按效力状态 + 标题中的修正年份排序（现行有效优先、年份新者优先）。"""
    status = doc.get("effective_status", "")
    pri = _STATUS_PRIORITY.get(status, 4)
    # 从标题提取 4 位年份，取最新
    import re

    years = re.findall(r"(?:19|20)\d{2}", doc.get("title", ""))
    latest_year = max(int(y) for y in years) if years else 0
    # 返回 (状态优先级, -年份) 使得 sort 后优先
    return (pri, -latest_year)


def _to_chinese_numeral(num_str: str) -> str:
    """阿拉伯数字转中文数字（支持 1-99，够法规条款使用）。"""
    if not num_str.isdigit():
        return ""
    n = int(num_str)
    if n < 1 or n > 99:
        return ""
    if n <= 10:
        return "十" if n == 10 else _CN_DIGITS[n]
    tens, ones = divmod(n, 10)
    out = ""
    if tens > 1:
        out += _CN_DIGITS[tens]
    out += "十"
    if ones:
        out += _CN_DIGITS[ones]
    return out


def _is_case(row: dict) -> bool:
    title = row.get("title") or ""
    return row.get("category") in ("司法解释", "裁判文书", "案例") or any(
        k in title for k in ("案例", "批复", "答复", "决定", "判例", "公报")
    )


@dataclass(frozen=True)
class _DenseSnapshot:
    matrix: np.ndarray
    norms: np.ndarray
    ids: list[str]
    metas: list[dict]
    cases: np.ndarray


class VectorStore:
    """内存向量库，磁盘持久化到 vector_store_dir。"""

    def __init__(self, store_dir: Path) -> None:
        self.store_dir = store_dir
        self.store_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._bm25: Bm25Index | None = None
        self._matrix = np.empty((0, 0), dtype=np.float32)
        self._snapshot: _DenseSnapshot | None = None
        self._metas: list[dict] = []
        self._ids: list[str] = []
        self._id_set: set[str] = set()
        self._loaded = False
        self._files = IndexFiles(store_dir, settings.embedding_model)
        self._version: str | None = None

    # ---------- 持久化 ----------
    def _install(self, version: str, matrix: np.ndarray, rows: list[dict]) -> None:
        ids = [row["id"] for row in rows]
        norms = np.linalg.norm(matrix, axis=1) + 1e-9
        matrix.flags.writeable = False
        cases = np.fromiter(map(_is_case, rows), dtype=bool, count=len(rows))
        snapshot = _DenseSnapshot(matrix, norms, ids, rows, cases)
        id_set = set(ids)
        self._version = version
        self._ids = ids
        self._id_set = id_set
        self._metas = rows
        self._matrix = matrix
        self._snapshot = snapshot
        self._bm25 = None

    def _commit(self, matrix: np.ndarray, rows: list[dict]) -> None:
        with self._files.publish(self._version, matrix, rows) as version:
            self._install(version, matrix, rows)

    def save(self) -> None:
        """显式持久化存量数据的元数据修订。"""
        self.load()
        with self._lock:
            self._commit(self._matrix, self._metas)

    def archive(self, archive: ZipFile) -> None:
        """归档一份完整的当前版本，保留旧快照使用的扁平路径。"""
        self.load()
        with self._lock:
            if self._version in (None, "legacy"):
                self.save()
            assert self._version
            self._files.read(self._version)
            directory = self._files.directory(self._version)
            for name in (*FILES, MANIFEST):
                if (directory / name).is_file():
                    archive.write(directory / name, arcname=f"vectorstore/{name}")

    @contextmanager
    def restoring(self, matrix: np.ndarray, rows: list[dict]):
        """在其他快照内容恢复成功后再更新内存，异常时回退磁盘指针。"""
        with self._lock:
            # 当前版本损坏时也允许使用通过校验的备份修复。
            expected = self._version if self._loaded else self._files.current()[0]
            with self._files.publish(expected, matrix, rows) as version:
                yield
                self._install(version, matrix, rows)
                self._loaded = True

    def load(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if not self._loaded:
                version, _ = self._files.current()
                if version:
                    self._install(version, *self._files.read(version))
                self._loaded = True

    # ---------- 写入 ----------
    def add_chunks(self, chunks: list, vectors: list[list[float]] | None = None,
                   doc_meta: dict | None = None) -> int:
        """添加 Chunk 列表；可传入预计算向量与文档级元数据（效力状态等）。返回新增数量。"""
        vecs = vectors if vectors is not None else embed_texts([c.text for c in chunks])
        return self.add_documents([(chunks, vecs, doc_meta)])

    def add_documents(self, documents: list[tuple[list, list[list[float]], dict | None]]) -> int:
        """同批文档只发布一次，各文档独立保留效力信息。"""
        self.load()
        if any(len(vectors) != len(chunks) for chunks, vectors, _ in documents):
            raise ValueError("待入库分块与向量数量不一致")
        entries = ((chunk, vector, meta) for chunks, vectors, meta in documents
                   for chunk, vector in zip(chunks, vectors))
        with self._lock:
            new_ids: set[str] = set()
            new_vectors, rows = [], []
            for chunk, vec, doc_meta in entries:
                cid = f"{chunk.doc_id}#{chunk.chunk_index}"
                if cid in self._id_set or cid in new_ids:
                    continue
                new_ids.add(cid)
                new_vectors.append(vec)
                meta = {
                    "doc_id": chunk.doc_id,
                    "title": chunk.title,
                    "category": chunk.category,
                    "article": chunk.article,
                    "page": chunk.page,
                    "text": chunk.text,
                    "chunk_index": chunk.chunk_index,
                    "bian": getattr(chunk, "bian", "") or "",
                    "chapter": getattr(chunk, "chapter", "") or "",
                    "section": getattr(chunk, "section", "") or "",
                }
                if doc_meta:
                    meta.update(doc_meta)
                rows.append({**meta, "id": cid})
            if rows:
                matrix = np.asarray(new_vectors, dtype=np.float32)
                if len(self._matrix):
                    matrix = np.concatenate((self._matrix, matrix), axis=0)
                self._commit(matrix, self._metas + rows)
            return len(rows)

    def remove_doc(self, doc_id: str) -> int:
        """删除某文档的全部块。返回删除数量。"""
        self.load()
        with self._lock:
            kept = [i for i, m in enumerate(self._metas) if m["doc_id"] != doc_id]
            removed = len(self._ids) - len(kept)
            if removed:
                matrix = self._matrix[kept] if kept else np.empty((0, 0), np.float32)
                self._commit(matrix, [self._metas[i] for i in kept])
            return removed

    # ---------- 检索 ----------
    def candidates(self, query: str, top_k: int, min_score: float, case_k: int):
        """三个通道固定在同一个版本，向量打分结果也用于关联案例。"""
        self.load()
        with self._lock:
            if not self._ids:
                return [], [], [], []
            if self._bm25 is None:
                self._bm25 = Bm25Index(self._ids, self._metas)
            index = self._bm25
            articles = self._search_by_article(query, top_k)
            snapshot = self._snapshot
        sparse = index.search(query, top_k)
        ranked = self._dense_scores(query, snapshot)
        dense = self._dense_hits(ranked, top_k, min_score)
        cases = self._case_hits(ranked, case_k) if case_k else []
        return articles, dense, sparse, cases

    def _dense_scores(self, query: str, snapshot=None):
        from app.services.embeddings import is_embedder_ready

        if snapshot is None:
            self.load()
            with self._lock:
                snapshot = self._snapshot
        if snapshot is None or not len(snapshot.matrix) or not is_embedder_ready():
            return None
        matrix = snapshot.matrix
        try:
            q = np.asarray(embed_query(query), dtype=np.float32)
        except Exception:
            return None
        if q.shape != (matrix.shape[1],):
            return None
        q = q / (np.linalg.norm(q) + 1e-9)
        scores = (matrix @ q).reshape(-1) / snapshot.norms
        return scores, np.argsort(-scores), snapshot

    def search_dense(self, query: str, top_k: int = 20, min_score: float = 0.0) -> list[dict]:
        return self._dense_hits(self._dense_scores(query), top_k, min_score)

    @staticmethod
    def _dense_hits(ranked, top_k: int, min_score: float) -> list[dict]:
        if ranked is None:
            return []
        scores, order, snapshot = ranked
        ids, metas = snapshot.ids, snapshot.metas
        order = order[:top_k]
        results: list[dict] = []
        for i in order:
            score = float(scores[i])
            if score < min_score:
                continue
            m = metas[i]
            results.append(
                {
                    "id": ids[i],
                    "doc_id": m["doc_id"],
                    "title": m["title"],
                    "category": m["category"],
                    "article": m.get("article", ""),
                    "page": m.get("page", 0),
                    "text": m.get("text", ""),
                    "score": round(score, 4),
                    "match": "vector",
                    "effective_status": m.get("effective_status", ""),
                    "effective_detail": m.get("effective_detail", ""),
                    "bian": m.get("bian", ""),
                    "chapter": m.get("chapter", ""),
                    "section": m.get("section", ""),
                }
            )
        return results

    def search(self, query: str, top_k: int = 6, min_score: float = 0.0) -> list[dict]:
        """默认走混合检索（BM25 + 稠密 + 条款精确 + 重排）。"""
        from app.services.hybrid_retrieve import hybrid_search

        return hybrid_search(query, top_k=top_k, min_score=min_score, store=self)

    def search_with_cases(self, query: str, top_k: int, min_score: float, case_k: int):
        from app.services.hybrid_retrieve import retrieve

        return retrieve(self, query, top_k, min_score, case_k)

    # ---------- 案例推荐检索 ----------
    def guide_articles(self, keys: list[tuple[str, str]]) -> list[dict]:
        """从同一索引版本补查阅读提示指向的完整条文，避免只按相似度漏召回。"""
        self.load()
        wanted = set(keys)
        with self._lock:
            return [{**m, "score": 1.0, "match": "article"} for m in self._metas
                    if (m.get("title"), m.get("article")) in wanted]

    def search_cases(self, query: str, top_k: int = 4) -> list[dict]:
        """相似案例推荐：语义检索 + 案例特征过滤。

        案例特征：类别为「司法解释」，或标题含 案例/批复/答复/决定/判例/指导案例 等。
        """
        return self._case_hits(self._dense_scores(query), top_k)

    @staticmethod
    def _case_hits(ranked, top_k: int) -> list[dict]:
        if ranked is None:
            return []
        scores, order, snapshot = ranked
        ids, metas = snapshot.ids, snapshot.metas
        order = order[snapshot.cases[order]]

        results: list[dict] = []
        seen_docs: set[str] = set()
        for i in order:
            if len(results) >= top_k:
                break
            m = metas[i]
            title = m.get("title", "")
            category = m.get("category", "")
            if m.get("doc_id") in seen_docs:
                continue
            seen_docs.add(m["doc_id"])
            results.append(
                {
                    "id": ids[i],
                    "doc_id": m["doc_id"],
                    "title": title,
                    "category": category,
                    "article": m.get("article", ""),
                    "page": m.get("page", 0),
                    "text": m.get("text", ""),
                    "score": round(float(scores[i]), 4),
                }
            )
        return results

    def _search_by_article(self, query: str, top_k: int) -> list[dict]:
        """从查询中提取「第X条/章」并做精确匹配。

        若查询提到法律名（如「劳动合同法第三十九条」），只匹配该文档的条款，
        避免跨法律同名条款（宪法/专利法都有第39条）干扰。
        """
        import re

        m = ARTICLE_REFERENCE_RE.search(query)
        if not m or not (target := article_key(m[0])):
            return []

        # 提取查询中的法律名（形如「XX法」「XX条例」「XX办法」）
        law_match = re.search(r"([\u4e00-\u9fff]{2,12}(?:法|条例|办法|规定|细则|规章))", query)
        law_name = law_match.group(1) if law_match else ""

        out = []
        for i, meta in enumerate(self._metas):
            key = article_key(meta.get("article") or "")
            if not key or key[:2] != target[:2]:
                continue
            if law_name and law_name not in meta.get("title", ""):
                continue
            label = article_label(meta)
            if article_key(label) != target:
                continue
            out.append({
                "id": self._ids[i],
                "doc_id": meta["doc_id"],
                "title": meta["title"],
                "category": meta["category"],
                "article": label,
                "page": meta["page"],
                "text": meta["text"],
                "score": 1.0,
                "match": "article",
                "effective_status": meta.get("effective_status", ""),
                "effective_detail": meta.get("effective_detail", ""),
            })
            if len(out) >= top_k:
                break
        return out

    # ---------- 统计 ----------
    def stats(self) -> dict:
        self.load()
        docs: dict[str, dict] = {}
        with self._lock:
            metas = self._metas
        for m in metas:
            d = docs.setdefault(m["doc_id"], {"title": m["title"], "category": m["category"], "chunks": 0})
            d["chunks"] += 1
        return {"chunk_count": len(metas), "doc_count": len(docs), "docs": docs}

    def doc_list(self) -> list[dict]:
        self.load()
        docs: dict[str, dict] = {}
        for raw in self._metas:
            m = normalize_hit(raw)
            d = docs.setdefault(
                m["doc_id"],
                {
                    "doc_id": m["doc_id"],
                    "title": m["title"],
                    "category": m["category"],
                    "chunks": 0,
                    "effective_status": m.get("effective_status", ""),
                    "effective_detail": m.get("effective_detail", ""),
                },
            )
            # 不能用第一条已核验的结果覆盖同一文档中未经核验的片段。
            if d["effective_status"] == "现行有效" and m["effective_status"] != "现行有效":
                d.update(effective_status=m["effective_status"], effective_detail=m["effective_detail"])
            d["chunks"] += 1
        return sorted(docs.values(), key=lambda x: x["doc_id"])


_store: VectorStore | None = None
_store_lock = threading.Lock()


def get_store() -> VectorStore:
    global _store
    with _store_lock:
        if _store is None:
            store = VectorStore(settings.vector_store_dir)
            store.load()
            _store = store
        return _store


def reset_store() -> None:
    """恢复索引后同时丢弃当前进程的向量和 BM25 快照。"""
    global _store
    with _store_lock:
        _store = None


@contextmanager
def restoring_index(matrix: np.ndarray, rows: list[dict]):
    """恢复期间阻止新请求获取尚未提交的索引实例。"""
    global _store
    with _store_lock:
        store = _store or VectorStore(settings.vector_store_dir)
        with store.restoring(matrix, rows):
            yield
        _store = store
