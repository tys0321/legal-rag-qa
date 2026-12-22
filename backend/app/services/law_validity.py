"""国家法律法规数据库的离线核验记录。只认可与该次复核相同的选编和完整条文。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re

from app.core.config import PROJECT_ROOT, settings

# 本地记录的复核周期，不是法规本身的有效期限。
REVIEW_INTERVAL = timedelta(days=30)
DATABASE = "国家法律法规数据库"


@dataclass(frozen=True)
class Review:
    document_id: str
    category: str
    effective: date
    checked: date
    articles: dict[str, str]

    def detail(self) -> str:
        return f"{DATABASE} · {self.checked} 核验有效。本版本自 {self.effective} 施行，较早发生的事项需另核对适用版本。"


def today() -> date:
    return datetime.now(timezone(timedelta(hours=8))).date()


@lru_cache(maxsize=2)
def _reviews(root: Path) -> dict[str, Review]:
    try:
        records = json.loads((PROJECT_ROOT / "configs/law_validity.json").read_text("utf-8"))
        catalog = json.loads((PROJECT_ROOT / "configs/public_laws.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(records, dict) or not isinstance(catalog, list):
        return {}
    result = {}
    for item in catalog:
        try:
            title = item["title"]
            row = records[title]
            if (row["status"] != "有效" or row["category"] != item["category"]
                    or row["sha256"] != item["sha256"] or not re.fullmatch("[a-f0-9]{32}", row["id"])):
                continue
            effective = date.fromisoformat(row["effective"])
            checked = date.fromisoformat(row["checked_on"])
            if not date.fromisoformat(row["published"]) <= effective <= checked:
                continue
            path = root / item["category"] / (title + ".md")
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                continue
            data = path.read_bytes()
            if sha256(data).hexdigest() != row["sha256"]:
                continue
            articles = {line.partition(" ")[0]: line for line in data.decode().strip().split("\n\n")}
            result[title] = Review(row["id"], row["category"], effective, checked, articles)
        except (OSError, ValueError, TypeError, KeyError, RuntimeError):
            continue
    return result


@lru_cache(maxsize=4)
def _restrictions(path: Path, generation: int) -> tuple[str, dict]:
    data = json.loads(path.read_text("utf8"))
    checked = date.fromisoformat(data["checked"])
    if not isinstance(data["blocked"], dict) or checked > today():
        raise ValueError("Invalid archive review")
    return str(checked), data["blocked"]


def archive_warning(hit: dict) -> str:
    """目录比对只能排除风险文件，不能据此给全文授予有效标记。"""
    if not settings.library_db or not str(hit.get("id", "")).startswith("local:"):
        return ""
    path = settings.library_db.parent / "review" / "restrictions.json"
    try:
        checked, blocked = _restrictions(path, path.stat().st_mtime_ns)
    except FileNotFoundError:
        return ""
    except (KeyError, ValueError, TypeError, OSError):
        return "本地目录核对记录异常，请复核官方版本。"
    reason = blocked.get(hit.get("doc_id"))
    return f"{DATABASE} · {checked} 目录比对结果为{reason}。此文件不能作为现行依据。" if reason else ""


def lookup(title: str, article: str, text: str, category: str) -> tuple[Review | None, str]:
    """日期逐次判断，正文只在载入该快照时读取。绝不向外部发送用户问题。"""
    record = _reviews(Path(settings.kb_source_dir).resolve()).get(title)
    if not record or not article or not text:
        return None, ""
    if record.category != category or record.articles.get(article) != text:
        return None, "这段摘录未与已核验版本的完整条文匹配，不能确认其效力。"
    age = today() - record.checked
    if age < timedelta(0):
        return None, "核验日期晚于系统日期，本次不采用该记录。"
    if age > REVIEW_INTERVAL:
        return None, f"上次核验于 {record.checked}，已超过复核周期，尚未确认最新状态。"
    return record, ""
