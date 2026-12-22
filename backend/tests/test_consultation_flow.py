"""离线多轮咨询验收。使用真实路由、检索入口和引文校验，所有材料均为虚构。"""
import json
from unittest.mock import Mock

import pytest

from app.core.config import settings
from app.services import chat_service, llm, rag, slots


ORIGINAL = "房东不退押金，我该核对什么？"
FOLLOW_UP = "双方约定的退还日期是哪一天？"


@pytest.fixture
def flow(monkeypatch, tmp_path):
    messages, state = [], {}
    sessions = Mock()
    sessions.create.return_value = "example"
    sessions.get.side_effect = lambda sid, uid: {"id": sid} if (sid, uid) == ("example", 1) else None
    sessions.messages.side_effect = lambda *_: list(messages)

    def append(sid, role, content, uid, *, metadata=None):
        messages.append(dict(id=len(messages) + 1, role=role, content=content, metadata=metadata))
        return len(messages)

    sessions.append.side_effect = append
    monkeypatch.setattr(slots, "get_session_slots", lambda sid: state)
    monkeypatch.setattr(slots, "save_session_slots",
                        lambda sid, scene, slots: state.update(scene=scene, slots=slots))
    monkeypatch.setattr(settings, "kb_source_dir", tmp_path)
    monkeypatch.setattr(settings, "slot_guidance_enabled", False)
    monkeypatch.setattr(settings, "critic_enabled", False)
    monkeypatch.setattr(settings, "risk_l2_amount_yuan", 500000)
    monkeypatch.setattr(settings, "context_snip_chars", 420)

    excerpt = "房东登记押金退还记录"
    hit = dict(id="r", doc_id="sample", title="甲示范法", article="第一条", category="法律",
               text="第一条 " + excerpt + "。", score=0.9)
    store = Mock()
    store.search_with_cases.return_value = ([hit], [])
    monkeypatch.setattr(rag, "get_store", lambda: store)
    model = Mock(return_value=json.dumps({
        "claims": [{"source": 1, "quote": excerpt, "text": excerpt}],
        "follow_up": FOLLOW_UP,
    }, ensure_ascii=False))
    monkeypatch.setattr(llm, "chat", model)
    monkeypatch.setattr(rag, "chat", model)
    service = chat_service.ChatService(sessions)

    def ask(text, uid=1):
        return service.ask(text, "example" if messages else None, uid)[0]

    return ask, store.search_with_cases, model, messages


def test_follow_up_and_correction_reach_search_without_replaying_assistant(flow):
    ask, search, model, messages = flow
    first = ask(ORIGINAL)
    assert first.mode == "slow" and first.sources and FOLLOW_UP in first.answer
    assert ask("上周三。").sources
    second_query = search.call_args.args[0]
    assert "押金" in second_query and "上周三" in second_query
    assert FOLLOW_UP not in second_query and "甲示范法" not in second_query
    assert ask("更正一下，是上周五。").sources
    corrected = search.call_args.args[0]
    assert "押金" in corrected and "上周五" in corrected and "上周三" not in corrected
    assert FOLLOW_UP not in corrected and "甲示范法" not in corrected
    visible = [m["content"] for m in model.call_args.args[0] if m["role"] != "system"]
    assert "上周五" in visible[-1]
    assert all("上周三" not in m and FOLLOW_UP not in m for m in visible)
    assert search.call_count == model.call_count == 3
    assert [m["content"] for m in messages if m["role"] == "user"] == [
        ORIGINAL, "上周三。", "更正一下，是上周五。",
    ]
    assert messages[-1]["metadata"]["sources"][0]["id"] == "r"


def test_new_topic_clears_old_risk_evidence_and_prior_messages(flow):
    ask, search, model, _ = flow
    assert ask("房东不退80万元押金，我该核对什么？").risk_level == "L2"
    assert ask("那我还需要哪些凭证？").force_lawyer_cta
    assert "押金" in search.call_args.args[0]
    search.return_value = ([dict(id="w", doc_id="next", title="乙示范法", article="第二条",
                                 category="法律", text="第二条 登记工资清单。", score=0.8)], [])
    model.return_value = '{"claims":[]}'
    result = ask("另一个问题，公司拖欠工资怎么办？")
    assert result.risk_level == "L3" and not result.force_lawyer_cta
    assert not result.sources and result.confidence == "low"
    assert "工资" in search.call_args.args[0] and "押金" not in search.call_args.args[0]
    assert all("押金" not in m["content"] and FOLLOW_UP not in m["content"]
               for m in model.call_args.args[0] if m["role"] != "system")


def test_safety_block_preempts_pending_follow_up_and_search(flow):
    ask, search, model, _ = flow
    assert FOLLOW_UP in ask(ORIGINAL).answer
    for text in ("我被刑事拘留了", "那我该怎么办？"):
        result = ask(text)
        assert result.mode == "risk_block" and not result.sources
    assert search.call_count == model.call_count == 1


def test_other_user_cannot_continue_pending_follow_up(flow):
    ask, search, model, messages = flow
    ask(ORIGINAL)
    with pytest.raises(ValueError, match="会话不存在"):
        ask("上周三。", uid=2)
    assert len(messages) == 2 and search.call_count == model.call_count == 1
