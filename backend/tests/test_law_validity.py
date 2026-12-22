"""用虚构选编验证时效标记和历史引用重查，不依赖网络和本机法规目录。"""
from datetime import date, timedelta
from hashlib import sha256
import json

import pytest

from app.services import effective, law_validity
from app.core.config import PROJECT_ROOT


CHECKED = date(2026, 1, 15)
TEXT = "第一条 交接时核对清册。"
HIT = dict(title="示例法", category="法律", article="第一条", text=TEXT, match="lexical",
           effective_status="效力待核实")


@pytest.fixture
def reviewed(monkeypatch, tmp_path):
    root = tmp_path / "laws"
    folder = root / "法律"
    folder.mkdir(parents=True)
    local = folder / "示例法.md"
    local.write_bytes(TEXT.encode())
    item = dict(title="示例法", category="法律", sha256=sha256(local.read_bytes()).hexdigest())
    row = dict(**item, id="a" * 32, status="有效", checked_on=str(CHECKED),
               published="2023-10-01", effective="2024-01-01")
    config = tmp_path / "configs"
    config.mkdir()
    (config / "public_laws.json").write_text(json.dumps([item]), encoding="utf8")
    (config / "law_validity.json").write_text(json.dumps({"示例法": row}), encoding="utf8")
    monkeypatch.setattr(law_validity, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(law_validity.settings, "kb_source_dir", root)
    monkeypatch.setattr(law_validity, "today", lambda: CHECKED)
    return local


def test_verified_history_and_lexical_use_same_exact_source(reviewed):
    payload = dict(sources=[HIT, None], answer="历史答复")
    updated = effective.refresh_sources(payload)
    hit = updated["sources"][0]
    assert hit["effective_status"] == "现行有效" and hit["effective_id"] == "a" * 32
    assert all(s in hit["effective_detail"] for s in ("国家法律法规数据库", "2024-01-01", str(CHECKED)))
    assert updated["sources"][1] is None and updated["answer"] == payload["answer"]
    assert payload["sources"][0]["effective_status"] == "效力待核实"


@pytest.mark.parametrize("change", [
    {"title": "其他规定"}, {"article": "第二条"}, {"text": TEXT[:-2]}, {"text": TEXT + "修改。"},
    {"category": "案例"}, {"effective_status": "已修订"}, {"effective_status": "已废止"},
])
def test_old_stamp_cannot_follow_another_source(reviewed, change):
    verified = effective.normalize_hit(HIT)
    changed = effective.normalize_hit({**verified, **change})
    assert changed["effective_status"] != "现行有效" and not changed.get("effective_id")
    assert "核验有效" not in changed["effective_detail"]
    if change.get("effective_status") == "已废止":
        assert not effective.answer_sources([changed])


def test_file_hash_change_invalidates_the_whole_document(reviewed):
    reviewed.write_bytes((TEXT + "\n\n第二条 其他内容。").encode())
    assert effective.normalize_hit(HIT)["effective_status"] == effective.PENDING_STATUS


@pytest.mark.parametrize("delta", [-1, 31])
def test_date_checked_on_every_read_even_with_cached_source(reviewed, monkeypatch, delta):
    verified = effective.normalize_hit(HIT)
    assert verified.get("effective_id")
    monkeypatch.setattr(law_validity, "today", lambda: CHECKED + timedelta(days=delta))
    old = effective.normalize_hit(verified)
    assert old["effective_status"] == effective.PENDING_STATUS and not old.get("effective_id")
    assert "核验" in old["effective_detail"]


def test_validity_records_track_the_pinned_catalog():
    config = PROJECT_ROOT / "configs"
    catalog = json.loads((config / "public_laws.json").read_text("utf8"))
    records = json.loads((config / "law_validity.json").read_text("utf8"))
    for item in catalog:
        row = records[item["title"]]
        assert row["sha256"] == item["sha256"] and row["category"] == item["category"]
        assert date.fromisoformat(row["published"]) <= date.fromisoformat(row["effective"]) <= date.fromisoformat(row["checked_on"])
        assert row["status"] == "有效" and len(row["id"]) == 32
