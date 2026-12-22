"""结果分段来自核验后的数据，模型不能直接提交界面内容。"""
from __future__ import annotations

import json
from unittest.mock import Mock

import pytest

from app.api import chat
from app.core.config import settings
from app.schemas.chat import ChatRequest, ChatResponse
from app.services import article_selection, rag, reading_guides
from app.services.critic import CriticResult


@pytest.fixture
def rows(monkeypatch, tmp_path):
    first = dict(id="a", doc_id="doc", title="甲示范法", article="第一条",
                 category="法律", text="第一条 保管交接清单。", score=0.98, internal=True)
    second = dict(first, id="b", article="第二条", text="第二条 核对交接编号。")
    store = Mock()
    items = [first, second]
    store.search_with_cases.return_value = items, []
    monkeypatch.setattr(rag, "get_store", lambda: store)
    monkeypatch.setattr(settings, "critic_enabled", False)
    monkeypatch.setattr(settings, "kb_source_dir", tmp_path)
    monkeypatch.setattr(settings, "context_snip_chars", 420)
    return items


def ask(plan, question="如何核对交接编号和交接清单？"):
    return rag.answer_slow(question, generate=Mock(return_value=json.dumps(plan)))


def claims():
    return [{"source": 2, "quote": "核对交接编号", "text": "注意核对交接编号"},
            {"source": 1, "quote": "保管交接清单", "text": "注意保管交接清单"}]


def test_sections_match_api_and_persisted_view(rows, monkeypatch):
    follow_up = "已经核对过编号了吗？"
    result = ask({"claims": claims(), "follow_up": follow_up})
    result.critic_issues.append("private_diagnostic")
    assert result.answer == (
        "**检索材料摘录**\n\n第二条 核对交接编号[1]。\n\n第一条 保管交接清单[2]。"
        "\n\n以上摘录供核对一般规则，具体情况是否符合适用条件仍需确认。"
        "\n\n**还需核对**\n\n已经核对过编号了吗？\n\n请核对事项发生时适用的法规版本。"
    )
    mock = Mock()
    mock.ask.return_value = result, "session", 42
    monkeypatch.setattr(chat, "get_chat_service", lambda: mock)
    response = chat.chat_endpoint(ChatRequest(message="交接问题"), {"id": 9})
    view = response.model_dump(mode="json")
    assert [x["id"] for x in view["sources"]] == ["b", "a"]
    assert [s["kind"] for s in view["answer_sections"]] == [
        "excerpt", "excerpt", "notice", "follow_up", "validity",
    ]
    assert [s["source_refs"] for s in view["answer_sections"]] == [[1], [2], [], [], []]
    assert view["answer_sections"][3]["text"] == follow_up
    saved = result.message_metadata()
    assert saved["answer_sections"] == view["answer_sections"]
    assert not any(token in json.dumps(saved) for token in ("internal", "private_diagnostic", "claims", "quote"))
    del view["answer_sections"]
    assert ChatResponse.model_validate(view).answer_sections == []


def test_guide_and_materials_always_follow_final_source_numbers(rows, monkeypatch):
    rows[1]["text"] = "第二条 按第一条核对交接编号。"
    monkeypatch.setattr(article_selection, "_snapshot", lambda _: {
        (r["title"], r["article"], r["text"]) for r in rows
    })
    monkeypatch.setattr(reading_guides, "match_guide", lambda q, hit: (
        {"focus": "清单保管", "hint": "先核对清单", "materials": ["交接记录"]} if hit["id"] == "a" else None
    ))
    result = ask({"sources": [2, 1]}, "如何核对交接编号和交接清单，需要哪些凭证？")
    guide, materials, *body = result.answer_sections
    assert (guide.kind, guide.title, guide.text, guide.source_refs) == ("guide", "清单保管", "先核对清单[2]。", [2])
    assert materials.kind == "materials" and "交接记录" in materials.text and not materials.source_refs
    assert result.answer.startswith("**清单保管**\n\n先核对清单[2]。\n\n" + materials.text)
    assert [s.kind for s in body] == ["excerpt", "excerpt", "notice", "notice", "validity"]
    assert body[2].text == article_selection.CROSS_REFERENCE_NOTICE
    assert body[0].source_refs == [1] and body[1].source_refs == [2]


@pytest.mark.parametrize("unsafe", [
    {"claims": claims(), "answer_sections": [{"kind": "analysis", "text": "必然胜诉"}]},
    {"claims": [claims()[0], {**claims()[1], "quote": "凭空编造的原文"}]},
    {"claims": []},
])
def test_rejected_plan_never_supplies_a_section(rows, unsafe):
    result = ask(unsafe)
    assert not result.sources
    assert [s.kind for s in result.answer_sections] == ["notice"]
    assert result.answer_sections[0].text == result.answer
    assert "胜诉" not in result.answer and "交接编号" not in result.answer


def test_no_basis_can_still_carry_a_safe_question(rows, monkeypatch):
    monkeypatch.setattr(article_selection, "_snapshot", lambda _: {
        (r["title"], r["article"], r["text"]) for r in rows
    })
    result = ask({"sources": [], "missing": "约定"}, "我想核对合同约定。")
    notice, follow_up = result.answer_sections
    assert (notice.kind, follow_up.kind) == ("notice", "follow_up")
    assert result.answer == notice.text + follow_up.text
    assert not result.sources and not notice.source_refs and not follow_up.source_refs


def test_critic_analysis_and_replacement_have_distinct_labels(rows, monkeypatch):
    monkeypatch.setattr(settings, "critic_enabled", True)
    monkeypatch.setattr(rag, "self_critic", lambda *_: CriticResult(ok=True))
    result = ask({"claims": claims(), "follow_up": "身份证号是什么？"})
    assert [s.kind for s in result.answer_sections] == ["analysis", "analysis", "validity"]
    assert result.answer_sections[0].text == "注意核对交接编号[1]。"
    revised = json.dumps({"claims": [claims()[1]]})
    monkeypatch.setattr(rag, "self_critic", lambda *_: CriticResult(ok=False, revised_answer=revised))
    result = ask({"claims": claims()})
    assert [s.kind for s in result.answer_sections] == ["excerpt", "notice", "validity"]
    assert result.answer_sections[0].text == "第一条 保管交接清单[1]。"
    assert "交接编号" not in result.answer


def test_fast_path_has_no_legal_sections(rows, monkeypatch):
    monkeypatch.setattr(rag, "chat", lambda *a, **kw: "**检索材料摘录**\n\n模仿标题[1]。")
    result = rag.answer_fast("你好")
    assert not result.answer_sections and not result.sources
