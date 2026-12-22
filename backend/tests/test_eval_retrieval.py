"""验证法规命中和检索通道分别计量，不依赖模型缓存。"""
import json
from pathlib import Path
import sys

import pytest

from app.repositories import vector_store


@pytest.mark.parametrize("match,exit_code", [("lexical", 2), ("bm25", 2), ("bm25+vector", 0)])
def test_require_vector_cannot_pass_on_title_alone(match, exit_code, tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import run_eval_citations

    questions = tmp_path / "set.json"
    report = tmp_path / "result.json"
    questions.write_text(json.dumps({"items": [{"question": "示例", "expected_laws": ["甲法"]}]}))
    store = vector_store.get_store()
    monkeypatch.setattr(store, "doc_list", lambda: [{"title": "甲法"}])
    monkeypatch.setattr(store, "search", lambda *a, **kw: [{"title": "甲法", "match": match}])
    monkeypatch.setattr(sys, "argv", ["eval", "--mode", "retrieval", "--require-vector",
                                     "--set", str(questions), "--out", str(report)])
    assert run_eval_citations.main() == exit_code
    result = json.loads(report.read_text(encoding="utf-8"))
    assert result["hit_rate"] == 1
    assert result["fallback_count"] == int(match == "lexical")
    assert result["vector_hit_queries"] == int(exit_code == 0)
