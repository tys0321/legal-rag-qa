"""多轮检索只保留用户陈述及其最新更正，不连接真实会话。"""
import pytest

from app.services.consultation_context import asks_for_detail, enrich_question


def conversation(scene="劳动用工", state=None):
    turns = []
    state = {} if state is None else state

    def ask(message, clarifying=False, waiting=False, skip=False):
        query, indices = enrich_question(message, turns, state, scene, waiting=waiting, skip_slots=skip)
        assert len(indices) <= 3 and all(type(index) is int for index in indices)
        assert "助理示例" not in query
        state.update(_context=indices, _clarifying=clarifying)
        turns.extend([dict(role="user", content=message), dict(role="assistant", content="助理示例")])
        return query

    return ask


def test_correction_removes_only_the_old_value_and_retains_issue_across_followups():
    ask = conversation()
    ask("公司拖欠我两个月工资怎么办？")
    result = ask("更正，是拖欠三个月工资。")
    assert "工资怎么办" in result and "三个月" in result and "两个月" not in result
    for question in ["那怎么证明？", "还需要什么？", "接下来怎么办？"]:
        result = ask(question)
        assert "三个月" in result and "两个月" not in result
        assert result.endswith("补充信息：" + question)


def test_correction_of_structured_fact_does_not_remove_an_unrelated_detail():
    ask = conversation()
    ask("月薪8000，公司拖欠工资怎么办？", clarifying=True)
    ask("有工资流水。")
    result = ask("更正一下，月薪9000")
    assert "8000" not in result and "月薪9000" in result
    assert "工资流水" in result and "拖欠工资" in result


def test_ambiguous_correction_replaces_the_last_reply():
    ask = conversation(scene="")
    ask("材料交接后怎么办？", clarifying=True)
    ask("上周三。")
    assert ask("记错了，是上周五。") == "材料交接后怎么办？\n补充信息：记错了，是上周五。"


def test_same_scene_new_question_becomes_new_anchor():
    ask = conversation()
    ask("公司决定辞退我怎么办？", clarifying=True)
    latest = "公司一直不给我交社保怎么办？"
    assert ask(latest) == latest
    query = ask("接下来要怎么做？")
    assert latest in query and "辞退" not in query


def test_slot_skip_and_choices_are_not_replayed_in_later_searches():
    ask = conversation("房屋租赁")
    first = "房东扣了押金怎么办？"
    ask(first)
    assert ask("请根据已有信息直接分析", waiting=True, skip=True) == first
    assert ask("那怎么证明？") == first + "\n补充信息：那怎么证明？"


def test_last_choice_letter_is_already_represented_in_structured_facts():
    ask = conversation("房屋租赁")
    first = "房东不退押金怎么办？"
    ask(first)
    assert ask("A", waiting=True, clarifying=True) == first
    assert ask("说地板有划痕。") == first + "\n补充信息：说地板有划痕。"


def test_context_budget_keeps_original_issue_and_full_current_message():
    ask = conversation()
    ask("欠薪" + "其他叙述" * 500 + "怎么维权？", clarifying=True)
    for index in range(5):
        ask(f"补充第{index}轮" + "详细经过" * 300)
    latest = "那" + "其他问题" * 300 + "呢？"
    query = ask(latest)
    assert query.startswith("欠薪") and "怎么维权" in query
    assert "第0轮" not in query and "第4轮" in query
    assert query.endswith(latest) and len(query) < len(latest) + 1000


@pytest.mark.parametrize(("mode", "text", "expected"), [
    ("slow", "**还需核对**\n\n何时收到？\n\n请核对版本。", True),
    ("slow", "何时收到？", True), ("slow", "未检索到。", False),
    ("fast", "你想了解什么？", False), ("slot", "请选择？", False),
])
def test_prompt_marker_does_not_turn_general_chat_into_a_case(mode, text, expected):
    assert asks_for_detail(mode, text) is expected
