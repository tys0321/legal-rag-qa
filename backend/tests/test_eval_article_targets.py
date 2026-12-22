"""用虚构数据区分条文入库、检索位置和回答中的来源。不读取已有索引。"""
import json
from pathlib import Path
from unittest.mock import Mock

import pytest


@pytest.fixture
def tool(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import eval_article_targets
    return eval_article_targets


def hit(law, number, match="bm25", text="隐藏原文"):
    return dict(title=law, article=number, match=match, text=text, doc_id="隐藏路径")


def test_coverage_rank_and_captured_source_are_independent(tool):
    questions = [{"id": str(i), "question": f"隐藏问题{i}"} for i in range(5)]
    targets = [{"id": str(i), "targets": [["甲法", f"第{i+1}条"]]} for i in range(5)]
    targets[3]["targets"].append(["乙法", "第六条之一"])
    wrong = hit("甲法实施条例", "第一条")
    first = hit("中华人民共和国甲法", "第一条", "article+vector")
    second = hit("甲法", "第二条")
    third = hit("甲法", "第三条")
    sub = hit("乙法", "第六条", text="第六条之一 隐藏原文")
    store = Mock()
    store._metas = [first, second, third, sub, wrong]
    store.search.side_effect = [
        [first],
        [hit("乙法", "第2条"), hit("甲法", "第二条之一"), second],
        [wrong] * 5 + [third],
        [wrong] * 6 + [sub],
        [hit("甲法", "第五条", "lexical")],
    ]
    answers = [
        {"id": "outside", "sources": []},
        {**questions[3], "sources": [wrong, sub], "answer": "隐藏回答"},
        {**questions[1], "sources": [first]},
        {**questions[0], "sources": []},
    ]
    report = tool.evaluate(store, targets, questions, answers)
    assert report["summary"] == {
        "total": 5, "covered": 4, "top1": 2, "top3": 3, "top6": 4,
        "vector_hit_queries": 1, "fallback_count": 1, "answer_total": 3, "answer_hits": 1,
    }
    items = report["items"]
    assert [item["rank"] for item in items] == [1, 3, 6, None, 1]
    assert len(items[3]["top6"]) == 6
    assert items[3]["covered"] and items[3]["answer_rank"] == 2
    assert not items[4]["covered"] and items[4]["fallback"] and "answer_rank" not in items[4]
    assert items[0]["vector"] and items[0]["answer_rank"] is None
    assert "隐藏" not in json.dumps(report, ensure_ascii=False)
    store.search.assert_called_with("隐藏问题4", top_k=6, min_score=0.0)


def test_headings_only_no_cross_reference_or_combining_different_sources(tool):
    store = Mock()
    store._metas = [
        hit("甲法", "", text="第十二条 正文参见第十一条。"),
        hit("乙法", "第十一条"),
    ]
    store.search.return_value = store._metas
    report = tool.evaluate(store, [{"id": "a", "targets": [["甲法", "第11条"], ["乙法", "第12条"]]}],
                           [{"id": "a", "question": "隐藏问题"}])
    assert report["summary"]["covered"] == report["summary"]["top6"] == 0
    assert report["items"][0]["top6"] == [("甲法", "第十二条"), ("乙法", "第十一条")]


@pytest.mark.parametrize("pairs", [[], ["甲法", "第一条"], [["甲法", "第一条正文"]], [["", "第一条"]],
                                   [["甲法", "第二章"]], [["甲法", "第0条"]], [["甲法", None]]])
def test_invalid_targets_rejected(tool, pairs):
    with pytest.raises(ValueError):
        tool.target_keys(pairs)


def test_reject_mixed_batches_and_empty_index(tool):
    target = {"id": "a", "targets": [["甲法", "第一条"]]}
    question = {"id": "a", "question": "隐藏问题"}
    store = Mock()
    store._metas = [hit("甲法", "第一条")]
    store.search.return_value = []
    for targets, answers in [
        ([target, target], None),
        ([target], [question, question]),
        ([target], [{"id": "b"}]),
        ([target], [{"id": "a", "question": "不同版本", "sources": []}]),
        ([dict(target, id="b")], None),
    ]:
        with pytest.raises(ValueError):
            tool.evaluate(store, targets, [question], answers)
    store._metas = []
    with pytest.raises(ValueError, match="索引为空"):
        tool.evaluate(store, [target], [question])


def test_cli_joins_both_banks_and_preserves_existing_output(tool, tmp_path, monkeypatch):
    from app.repositories import vector_store

    for key in ("RERANK_MODE", "HF_HUB_OFFLINE", "DEEPSEEK_API_KEY"):
        monkeypatch.setenv(key, "")
    store = Mock()
    store._metas = [hit("甲法", "第一条")]
    store.search.return_value = store._metas
    monkeypatch.setattr(vector_store, "get_store", lambda: store)
    monkeypatch.setattr(tool, "CONFIGS", tmp_path)
    questions = [{"id": key, "question": "模拟问题"} for key in ["a", "b"]]

    def save(name, data):
        (tmp_path / name).write_text(json.dumps(data), encoding="utf-8")

    save("eval_set_7scenes.json", {"items": questions[:1]})
    save("answer_review_questions.json", questions[1:])
    save("article_targets.json", [{"id": key, "targets": [["甲法", "第1条"]]} for key in ("a", "b")])
    for row in questions:
        save(row["id"], [dict(row, sources=store._metas)])
    out = tmp_path / "logs" / "report.json"
    argv = ["evaluate", "--answers", str(tmp_path / "a"), str(tmp_path / "b"), "--out", str(out)]
    monkeypatch.setattr("sys.argv", argv)
    tool.main()
    assert tool.load(out)["summary"]["answer_hits"] == 2
    original = out.read_bytes()
    with pytest.raises(SystemExit):
        tool.main()
    assert out.read_bytes() == original
