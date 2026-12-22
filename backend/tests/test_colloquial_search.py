"""口语线索只参与主题重排，不能进入引文核验。"""
from hashlib import sha256

import pytest

from app.services import legal_topics
from app.services.rerank import _heuristic_rerank, _heuristic_score


@pytest.mark.parametrize(("query", "topic"), [
    ("星期六排班照常出勤，工资怎么算？", "休息日加班"),
    ("房东把我的保证金扣了", "押金"),
    ("健身房充卡的钱怎么退款", "预付卡"),
    ("网站要对订单担责吗", "平台责任"),
    ("合同文本用的是统一模板", "格式条款"),
])
def test_hints_need_context_and_never_expand_evidence(query, topic):
    assert topic in legal_topics.ranking_hints(query)
    assert topic not in legal_topics.related_terms(query)


@pytest.mark.parametrize("query", [
    "周末能去健身房吗", "员工上班时间", "投标保证金是否有效",
    "参加比赛要充卡吗", "租房合同要签多久？另一个事，投标的保证金怎么交？",
])
def test_context_does_not_cross_questions(query):
    assert not legal_topics.ranking_hints(query)


@pytest.fixture
def rows(monkeypatch):
    rows = [
        dict(title="示例法", article="第一条", text="甲方保存凭证。", rrf_score=0.03),
        dict(title="示例法", article="第二条", text="乙方保存凭证。", rrf_score=0.02),
    ]
    entries = {r["article"]: {"terms": terms, "sha256": sha256(r["text"].encode()).hexdigest()}
               for r, terms in zip(rows, ("租房", "押金 退押金"))}
    monkeypatch.setattr(legal_topics, "_catalog", lambda: {"示例法": entries})
    return rows


def test_ranking_hint_only_applies_to_verified_topic(rows):
    query = "房东扣了我的保证金"
    assert _heuristic_rerank(query, rows, 1)[0]["text"] == "乙方保存凭证。"
    assert all("rerank_score" not in row for row in rows)
    rows[1]["text"] += "修订。"
    assert _heuristic_rerank(query, rows, 1)[0]["text"] == "甲方保存凭证。"


def test_named_article_disables_query_bonuses(rows):
    query = "《示例法》第 1 条中房东收保证金，如何退押金？"
    ranked = _heuristic_rerank(query, rows, 2)
    for row in ranked:
        labels = legal_topics.topics(row["title"], row["article"], row["text"])
        assert row["rerank_score"] == _heuristic_score(query, row, labels)


def test_question_focus_counts_only_last_clause(rows):
    query = "退押金是怎么回事，如何退押金？"
    row = _heuristic_rerank(query, rows, 1)[0]
    assert row["rerank_score"] > _heuristic_score(query, row, ("押金", "退押金"))
