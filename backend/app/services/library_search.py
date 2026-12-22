"""Read-only supplemental law search. Keep public, verified sources separate from local text."""
from contextlib import closing
from functools import lru_cache
import logging
from pathlib import Path
import re
import sqlite3
import unicodedata

from app.core.config import settings
from app.services.citation_verify import ARTICLE_REFERENCE_RE, article_key, article_label
from app.services.effective import normalize_hit

log = logging.getLogger("service.library")
_STOP = set("怎么 什么 能否 能不 不能 是否 可以 如何 对方 情况 需要 请问 规定 办法 法律 应该 应当 条例 一个 要求 哪些 关于 以及 申请".split())
_EXPANSIONS = (
    (re.compile(r"(?:住房)?公积金.{0,12}(?:不交|不缴|未交|未缴|欠缴|少缴|不支付|不给缴)"),
     "住房公积金 单位 按时 足额缴存 逾期缴存 少缴 督促 责令限期缴存"),
)


def _open(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)
    db.row_factory = sqlite3.Row
    return db


@lru_cache(maxsize=4)
def _titles(path, generation):
    with closing(_open(path)) as db:
        return sorted({Path(r[0]).stem for r in db.execute("SELECT id FROM files")}, key=len, reverse=True)


def _hit(row):
    return normalize_hit(dict(
        id=f"local:{row['id']}", doc_id=row["file"], title=row["title"], category=row["category"],
        article=row["article"], page=row["page"], text=row["text"], effective_status=row["status"],
        score=round(float(row["score"]), 5), match="local_fts",
    ))


def _locality(title, query):
    region = re.match(r"^(.{2,7}?)(?:自治区|自治州|自治县|省|市|县|区)", title)
    return bool(region and region[1] in query)


def _search(db, path, query, limit, cases, consultation):
    search_query = query
    for pattern, expansion in _EXPANSIONS:
        if pattern.search(query):
            search_query += " " + expansion
            break
    # Match a requested title before term ranking. Never substitute the same number in another law.
    names = _titles(path, path.stat().st_ctime_ns)
    named = next((name for name in names if name in query), "")
    if not named:
        named = next((name for name in names if name.startswith("中华人民共和国")
                      and name[7:] in query and len(name) >= 9), "")
    ref = ARTICLE_REFERENCE_RE.search(query)
    number = article_key(ref[0]) if ref else None
    if named and not cases:
        rows = db.execute("SELECT *,1.0 score FROM sections WHERE title=? ORDER BY id", (named,))
        matches = [row for row in rows if not number or article_key(article_label(dict(row))) == number]
        if number:
            # Keep different editions and fragments distinct. Fold only identical transcriptions.
            distinct = {}
            for row in matches:
                text = unicodedata.normalize("NFKC", row["text"])
                distinct.setdefault(re.sub(r"\s+", "", text), row)
            return [_hit(r) for r in list(distinct.values())[:limit]]
        topic = query.replace(named.removeprefix("中华人民共和国"), "").replace("中华人民共和国", "")
        tokens = set(re.findall(r"(?=([\w]{2}))", topic)) - _STOP
        matches.sort(key=lambda r: (-sum(t in r["text"] for t in tokens), not r["article"]))
        return [_hit(r) for r in matches[:limit]]

    tokens = list(dict.fromkeys(t for t in re.findall(r"(?=([\w]{2}))", search_query.lower())
                                if t not in _STOP and not t.isnumeric()))[:32]
    if not tokens:
        return []
    # Rare phrases narrow the posting lists. A query has a fixed work budget even during OCR.
    costs = []
    for token in tokens:
        n = db.execute("SELECT count(*) FROM (SELECT rowid FROM terms WHERE terms MATCH ? LIMIT 4001)",
                       ('"' + token + '"',)).fetchone()[0]
        if n:
            costs.append((n, token))
    if not costs:
        return []
    chosen = sorted(costs)[:6]
    # Intersect short keyword queries first. Join the ranked rowids only after limiting.
    phrases = ['"' + token + '"' for _, token in chosen]
    expr = " AND ".join(phrases)
    sql = """SELECT s.*, t.score FROM
             (SELECT rowid, -rank score FROM terms WHERE terms MATCH ? ORDER BY rank LIMIT ?) t
             JOIN sections s ON s.id=t.rowid"""
    if cases:
        sql += " WHERE s.category='司法解释'"
    cap = max(120 if cases else 60, limit*4)
    rows = db.execute(sql, (expr, cap)).fetchall()
    if not rows and len(chosen) > 1:
        expr = " OR ".join(term for (freq, _), term in zip(chosen, phrases) if freq < 4001)
        if expr:
            rows = db.execute(sql, (expr, cap)).fetchall()
    ranked = []
    for row in rows:
        title = row["title"]
        local = row["category"] == "地方法规"
        region = local and _locality(title, query)
        if consultation and local and not region:
            continue
        if number and number != article_key(row["article"]):
            continue
        overlap = sum(t in title or t in row["text"] for t in tokens)
        if overlap < min(2, len(costs)) or (consultation and len(tokens) > 5 and overlap < 3):
            continue
        ranked.append(((region, query in title, overlap, query in row["text"], not local, row["score"]), row))
    ranked.sort(key=lambda p: p[0], reverse=True)
    return [_hit(row) for _, row in ranked[:limit]]


def supplement(query, hits, limit, *, cases=False, consultation=False):
    """Prefer verified answers, keeping explicit requests for other laws reachable."""
    path = settings.library_db
    if not path or not query.strip():
        return hits
    query = query.split("\n\n【案情要素】", 1)[0][:420]
    try:
        with closing(_open(path)) as db:
            extra = _search(db, path, query, limit, cases, consultation)
    except (OSError, sqlite3.Error) as exc:
        log.warning("补充索引不可用 (%s)", type(exc).__name__)
        return hits
    if not extra:
        return hits
    name = extra[0]["title"].removeprefix("中华人民共和国")
    targeted = name in query
    if targeted and not any(h["title"] == extra[0]["title"] and
                            (not ARTICLE_REFERENCE_RE.search(query) or
                             article_key(h.get("article", "")) == article_key(extra[0]["article"]))
                            for h in hits):
        return extra
    if consultation and targeted:
        return hits
    if consultation and not _locality(name, query) and any(h.get("effective_id") for h in hits):
        # Don't suppress an entire legal domain for a weak match in the smaller curated set.
        terms = set(re.findall(r"(?=([\u4e00-\u9fff]{3}))", query))

        def overlap(hit):
            return sum(t in hit["title"] or t in hit["text"] for t in terms)

        if (not extra[0].get("article") or overlap(extra[0]) < 3
                or max(map(overlap, hits)) >= 2
                or extra[0].get("effective_status") == "版本受限"):
            return hits
        return [*extra[:2], *hits][:limit]
    first = 0 if cases or _locality(name, query) or query in name else max(1, limit//2)
    out, seen = [], set()
    for h in [*hits[:first], *extra, *hits[first:]]:
        key = h["title"], h.get("article"), re.sub(r"\s+", "", h["text"])
        if key not in seen:
            out.append(h)
            seen.add(key)
    return out[:limit]
