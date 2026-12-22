"""个人案件的本地提取、分类与并发保存测试。"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock

import pytest

from app.core.errors import AppError
from app.schemas.matter import MatterCreate
from app.services import personal_matter as personal
from app.services import slots


@pytest.mark.parametrize("text", [
    "月薪8k", "月薪8000美元", "月薪 8000 元 至 9000 元",
    "我月薪8000元，但同事月薪9000元", "我月薪8000元，月薪9000元。",
    "对方月薪15000元", "假设月薪9000", "月薪大概8000元",
    "上月工资只发了3000元", "2个月工资16000", "月薪8000.5元左右",
])
def test_uncertain_wage_is_left_for_confirmation(text):
    assert personal._monthly_wage(text) == ""


@pytest.mark.parametrize(("text", "expected"), [
    ("我月薪8,500.50元。", "8500.5"),
    ("月薪 1.35 万元", "13500"),
    ("月薪7千元\n月薪7000元", "7000"),
    ("月薪8000元\n更正，月薪是9000元", "9000"),
])
def test_wage_units_and_correction(text, expected):
    assert personal._monthly_wage(text) == expected


def test_explicit_answers_only_and_deduplicated_summary():
    messages = [
        {"role": "user", "content": "公司拖欠工资，怎么办？"},
        {"role": "assistant", "content": "猜测工资100000元", "metadata": {
            "waiting_for_slot": True,
            "need_slots": [{"options": [
                {"key": "A", "label": "已签订书面劳动合同"},
                {"key": "B", "label": "未签订书面合同"},
            ]}],
        }},
        {"role": "user", "content": "A"},
        {"role": "user", "content": "公司拖欠工资，我想追回工资。"},
        {"role": "user", "content": "请根据已有信息直接分析"},
    ]
    turns = personal._user_turns(messages)
    summary, claims = personal._summarize(turns, "劳动用工")
    assert summary == "公司拖欠工资\n已签订书面劳动合同"
    assert claims == "我想追回工资"
    assert personal._summarize([turns[0]], "劳动用工")[1] == ""


def test_preview_prefers_selected_scene_and_never_uses_internal_facts(monkeypatch):
    store = Mock()
    store.get.return_value = {"id": "session"}
    store.messages.return_value = [
        {"role": "user", "content": "工资未发"},
        {"role": "user", "content": "我的房东拒退押金，我希望退回押金，电话12345。"},
    ]
    monkeypatch.setattr(personal, "get_session_store", lambda: store)
    monkeypatch.setattr(personal.slots, "get_session_slots", lambda sid: {
        "slots": {"_start": 1, "monthly_wage": "9999", "claim": "要求模型回答"},
        "scene": "房屋租赁",
    })
    result = personal.preview(1, "session")
    assert result.title == "房屋租赁 · 押金退还"
    assert result.meta.claims == "我希望退回押金"
    assert result.meta.monthly_wage == ""
    assert "工资" not in result.meta.summary
    assert not any(item.done for item in result.meta.materials + result.meta.todos)


def test_each_bare_choice_maps_to_its_own_prompt_and_only_selected_label():
    prompt = slots.need_slots_payload(slots.missing_slots("劳动用工", {}))
    # 模拟升级前实际下发的选项，旧字母与当前文案无关。
    prompt[2]["options"][2]["label"] = "工伤或社保问题"
    messages = []
    for index, reply in enumerate(("B", "A", "C")):
        messages.extend([
            {"role": "assistant", "content": "助手正文不入档",
             "metadata": {"waiting_for_slot": True, "need_slots": prompt[index:]}},
            {"role": "user", "content": reply},
        ])
    turns = personal._user_turns(messages)
    assert turns == ["未签订书面合同", "不足一年", "工伤或社保问题"]
    assert personal._summarize(turns, "劳动用工") == ("未签订书面合同\n不足一年", "工伤或社保问题")


@pytest.mark.parametrize("state", [{}, {"_start": 2}, {"_start": 6}, {"_start": 8}])
def test_trailing_greetings_preserve_last_substantive_topic_only(monkeypatch, state):
    store = Mock()
    store.get.return_value = {"id": "session"}
    store.messages.return_value = [
        {"role": role, "content": content}
        for turn in ("房东没退押金", "公司拖欠工资，月薪8000元", "我希望补发工资", "谢谢", "好的，谢谢！")
        for role, content in [("user", turn), ("assistant", "示例答复")]
    ]
    monkeypatch.setattr(personal, "get_session_store", lambda: store)
    monkeypatch.setattr(slots, "get_session_slots", lambda sid: {"slots": state, "scene": ""})
    result = personal.preview(1, "session")
    assert result.meta.summary == "公司拖欠工资\n月薪8000元"
    assert result.meta.claims == "我希望补发工资"
    assert result.cause == "劳动用工"


def test_insurance_case_retains_selected_record_and_relevant_checklist(monkeypatch):
    store = Mock()
    store.get.return_value = {"id": "session"}
    needs = slots.need_slots_payload(slots.missing_slots("劳动用工", {"claim": "社保缴费"}))
    store.messages.return_value = [
        {"role": "user", "content": "老板不给我交社保怎么办？"},
        {"role": "assistant", "content": "缴费情况？", "metadata": {
            "waiting_for_slot": True, "need_slots": needs}},
        {"role": "user", "content": "B. 之前交过，后来有月份断缴"},
        {"role": "assistant", "content": "示例答复"},
    ]
    monkeypatch.setattr(personal, "get_session_store", lambda: store)
    monkeypatch.setattr(slots, "get_session_slots", lambda sid: {"slots": {"_start": 0}, "scene": "劳动用工"})
    result = personal.preview(1, "session")
    assert result.title == "劳动用工 · 社保缴费"
    assert "断缴" in result.meta.summary and "示例答复" not in result.meta.summary
    assert any("社保缴费明细" in item.label for item in result.meta.materials)


def test_greetings_alone_do_not_make_a_matter(monkeypatch):
    store = Mock()
    store.get.return_value = {"id": "session"}
    store.messages.return_value = [
        {"role": "user", "content": "你好！"},
        {"role": "assistant", "content": "您好，您想问什么？"},
        {"role": "user", "content": "好的，谢谢！"},
    ]
    monkeypatch.setattr(personal, "get_session_store", lambda: store)
    monkeypatch.setattr(slots, "get_session_slots", lambda sid: {"slots": {"_start": 2}, "scene": ""})
    with pytest.raises(AppError) as exc:
        personal.preview(1, "session")
    assert exc.value.status_code == 400


def test_cannot_convert_professional_matter_to_user_matter():
    pro = {"role_mode": "lawyer"}
    payload = {"meta": {"custom": 1}}
    assert personal.checked_update(pro, payload) == payload
    with pytest.raises(AppError):
        personal.checked_update(pro, {"role_mode": " USER "})


def test_simultaneous_save_is_idempotent_within_one_worker(monkeypatch):
    barrier = Barrier(2)
    saved = []
    body = MatterCreate(title="我的案件", role_mode="user", meta={"session_id": "sid"})
    monkeypatch.setattr(personal, "_checked_session", lambda user_id, sid: sid)
    monkeypatch.setattr(personal.repo, "has_session_matter", lambda uid, sid: bool(saved))

    def insert(uid, **kwargs):
        saved.append(kwargs)
        return kwargs

    monkeypatch.setattr(personal.repo, "create_matter", insert)

    def submit():
        barrier.wait(timeout=3)
        try:
            personal.create(1, body)
        except AppError as exc:
            return exc.status_code
        return 200

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _: submit(), range(2)))
    assert sorted(statuses) == [200, 409]
    assert len(saved) == 1
