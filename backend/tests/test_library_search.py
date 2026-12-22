"""Supplemental local-library retrieval guards."""
from __future__ import annotations

import re
import sqlite3

from app.core.config import settings
from app.services.library_search import supplement


def test_nonpayment_housing_fund_query_prioritizes_enforcement_articles(tmp_path, monkeypatch) -> None:
    path = tmp_path / "laws.sqlite3"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE files(id TEXT PRIMARY KEY);
        CREATE TABLE sections(id INTEGER PRIMARY KEY, file TEXT, title TEXT, category TEXT,
            article TEXT, page INTEGER, text TEXT, status TEXT);
        CREATE VIRTUAL TABLE terms USING fts5(name,body,detail=none);
    """)
    rows = [
        ("housing.docx", "住房公积金管理条例", "第十三条", "住房公积金管理中心应当设立专户。"),
        ("housing.docx", "住房公积金管理条例", "第二十条", "单位应当按时、足额缴存住房公积金，不得逾期缴存或者少缴。"),
        ("housing.docx", "住房公积金管理条例", "第三十八条", "单位逾期不缴或者少缴住房公积金的，由管理中心责令限期缴存。"),
    ]
    db.execute("INSERT INTO files VALUES (?)", ("housing.docx",))
    for title, law, article, text in rows:
        cursor = db.execute(
            "INSERT INTO sections(file,title,category,article,page,text,status) VALUES (?,?,?,?,?,?,?)",
            (title, law, "行政法规", article, 0, text, "效力待核实"),
        )
        terms = lambda value: " ".join(re.findall(r"(?=([\w]{2}))", value.lower()))
        db.execute("INSERT INTO terms(rowid,name,body) VALUES (?,?,?)",
                   (cursor.lastrowid, terms(law), terms(text)))
    db.commit()
    db.close()
    monkeypatch.setattr(settings, "library_db", path)

    hits = supplement("住房公积金不交怎么办", [], 6, consultation=True)

    assert hits
    assert hits[0]["title"] == "住房公积金管理条例"
    assert hits[0]["article"] in {"第二十条", "第三十八条"}
    assert all(hit["effective_status"] == "效力待核实" for hit in hits)
