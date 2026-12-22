"""个人案件追问。隔离数据库、模型和检索，使用真实 HTTP 路由验证保存与授权边界。"""
import json
from unittest.mock import Mock

import pytest

from app.repositories import database as db, matters
from app.services import personal_analysis
from .personal_case_http import CASES, client, create, draft, new_session


OTHER = {"X-Test-User": "2"}
QUESTION = "补发通知中列明了哪些月份？"
LAW = dict(id="law", doc_id="law", title="示范法", category="法律",
           article="第一条", text="示范材料", score=1)
REPORT = dict(facts="此前的案件事实", gaps="待核对发薪日", analysis="初步分析[1]", actions="核对原件")


@pytest.fixture
def path(client):
    body = draft(new_session(("user", "未授权会话甲")))
    body["meta"].update(summary="未授权摘要乙", events=[{"day": "2026-04-02", "label": "未授权事件丙"}])
    body["meta"]["materials"].append({"label": "已备齐的收条", "done": True})
    return f"{CASES}/{create(client, body)['id']}"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    blocked = Mock(side_effect=AssertionError("查看追问、保存和删除回答不应调用模型或检索"))
    monkeypatch.setattr(personal_analysis, "get_store", blocked)
    monkeypatch.setattr(personal_analysis, "chat", blocked)
    yield
    blocked.assert_not_called()


@pytest.fixture
def services(monkeypatch, offline):
    store = Mock()
    store.search.return_value = [LAW]
    model = Mock(return_value=json.dumps({**REPORT, "questions": [QUESTION]}))
    monkeypatch.setattr(personal_analysis.settings, "rerank_mode", "heuristic")
    monkeypatch.setattr(personal_analysis, "get_store", lambda: store)
    monkeypatch.setattr(personal_analysis, "chat", model)
    return store.search, model


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def follow(client, path):
    return ok(client.get(f"{path}/follow-up"))


def answer(client, path, question, text="已补发部分工资"):
    return client.post(f"{path}/follow-up", json={"key": question["key"], "answer": text})


def report(path, questions=None, **kwargs):
    payload = dict(**REPORT, sources=[LAW], risk_level="L3")
    if questions is not None:
        payload["questions"] = questions
    defaults = {"title": "案件初步分析", "payload": payload}
    return matters.add_artifact(1, int(path.split("/")[-1]), kind="opinion", **{**defaults, **kwargs})


def test_read_questions_without_network_or_copying_private_case_content(client, path):
    before = ok(client.get(path))
    state = follow(client, path)
    assert state["report_id"] is None and state["closed"] is False
    questions = state["questions"]
    assert len({q["key"] for q in questions}) == len(questions)
    assert all(q["prompt"].strip() for q in questions)
    assert [q["source"] for q in questions].count("material") == 1
    assert "核对工资单" in next(q["prompt"] for q in questions if q["source"] == "material")
    assert "已备齐的收条" not in str(questions) and "未授权" not in str(questions)
    facts = [q["prompt"] for q in questions if q["source"] == "case" and not q["key"].startswith("progress:")]
    assert facts
    assert ok(client.get(path)) == before
    assert follow(client, path) == state
    ok(client.patch(path, json={"cause": "房屋租赁"}))
    changed = follow(client, path)["questions"]
    assert any(q["source"] == "case" and not q["key"].startswith("progress:")
               and q["prompt"] not in facts for q in changed)


def test_answer_is_an_independent_record_deletion_restores_question(client, path):
    before = ok(client.get(path))["meta"]
    question = next(q for q in follow(client, path)["questions"] if q["source"] == "material")
    saved = ok(answer(client, path, question, "  暂时拿不到工资单。\n"))
    assert saved["kind"] == "followup" and saved["ref_record_id"] is None
    assert saved["payload"] == {**question, "answer": "暂时拿不到工资单。"}
    assert ok(client.get(path))["meta"] == before
    assert ok(client.get(f"{path}/guidance"))["missing_materials"] == 1
    assert question not in follow(client, path)["questions"]
    assert answer(client, path, question).status_code == 409
    assert ok(client.get(f"{path}/artifacts")) == [saved]
    url = f"{path}/artifacts/{saved['id']}"
    assert client.delete(url, headers=OTHER).status_code == 404
    ok(client.delete(url))
    assert question in follow(client, path)["questions"]
    assert not ok(client.get(f"{path}/artifacts"))


def test_repeatable_progress_retains_both_entries_and_trims_before_limit(client, path):
    q = next(q for q in follow(client, path)["questions"] if q["key"].startswith("progress:"))
    first = ok(answer(client, path, q, "  " + "甲" * 1500 + "　"))
    assert first["payload"]["answer"] == "甲" * 1500
    assert q in follow(client, path)["questions"]
    second = ok(answer(client, path, q, "又收到一笔款项"))
    assert ok(client.get(f"{path}/artifacts")) == [second, first]


@pytest.mark.parametrize("values", [
    {"answer": ""}, {"answer": "　   \n"}, {"answer": "甲" * 1501}, {"answer": False},
    {"key": ""}, {"key": None}, {"source": "report"}, {"prompt": "客户端替换了问题"},
])
def test_answer_schema_rejects_invalid_input_and_spoofed_metadata(client, path, values):
    q = follow(client, path)["questions"][0]
    body = {"key": q["key"], "answer": "补充内容", **values}
    assert client.post(f"{path}/follow-up", json=body).status_code == 422
    assert not ok(client.get(f"{path}/artifacts"))


def test_follow_up_permissions_and_stale_case_state(client, path):
    q = follow(client, path)["questions"][0]
    pro = matters.create_matter(1, role_mode="lawyer", title="专业案件")
    for target, headers, expected in [
        (path, OTHER, 404), (path, {"X-Test-User": "0"}, 401),
        (f"{CASES}/{pro['id']}", {}, 404), (f"{CASES}/9999", {}, 404),
    ]:
        url = target + "/follow-up"
        assert client.get(url, headers=headers).status_code == expected
        r = client.post(url, headers=headers, json={"key": q["key"], "answer": "不可写"})
        assert r.status_code == expected
    other = create(client, draft(new_session(("user", "同用户另一案"))))
    assert answer(client, f"{CASES}/{other['id']}", q).status_code == 409
    assert answer(client, path, {"key": "unknown-question"}).status_code == 409
    spoof = {"kind": "followup", "title": "伪造补充", "payload": {**q, "answer": "未授权"}}
    assert client.post(f"{path}/artifacts", json=spoof).status_code in {400, 422}
    ok(client.patch(path, json={"status": "closed"}))
    assert follow(client, path) == {"closed": True, "questions": [], "report_id": None}
    assert answer(client, path, q).status_code == 409
    assert not ok(client.get(f"{path}/artifacts"))
    ok(client.patch(path, json={"status": "open"}))
    assert q in follow(client, path)["questions"]


def test_stale_material_key_never_answers_changed_checklist_item(client, path):
    q = next(q for q in follow(client, path)["questions"] if q["source"] == "material")
    for replacement in [{"label": "别的材料", "done": False}, {"label": "核对工资单", "done": True}]:
        ok(client.patch(path, json={"meta": {"materials": [replacement]}}))
        assert answer(client, path, q).status_code == 409
    assert not ok(client.get(f"{path}/artifacts"))


def test_closing_case_after_question_lookup_prevents_insert(client, path, monkeypatch):
    question = follow(client, path)["questions"][0]
    execute = db.execute

    def close_before_insert(sql, params=()):
        if "INSERT INTO matter_artifacts" in sql:
            execute("UPDATE matters SET status = 'closed' WHERE id = ?", (int(path.split("/")[-1]),))
        return execute(sql, params)

    monkeypatch.setattr(db, "execute", close_before_insert)
    assert answer(client, path, question).status_code == 409
    assert follow(client, path)["closed"]
    assert not ok(client.get(f"{path}/artifacts"))


def test_legacy_case_with_invalid_checklist_and_claims_still_allows_progress(client):
    legacy = matters.create_matter(1, role_mode="user", title="旧案",
                                   meta={"materials": [None, {"label": " "}], "claims": ["非文本"]})
    path = f"{CASES}/{legacy['id']}"
    questions = follow(client, path)["questions"]
    assert all(q["source"] == "case" for q in questions)
    progress = next(q for q in questions if q["key"].startswith("progress:"))
    ok(answer(client, path, progress))


def test_latest_valid_system_report_only_and_old_report_fallback(client, path):
    old = report(path)
    previous = next(q for q in follow(client, path)["questions"] if q["source"] == "report")
    assert REPORT["gaps"] in previous["prompt"]
    latest = report(path, [QUESTION])
    report(path, ["不应显示的题目"], title="其他分析")
    report(path, ["不应显示的题目"], ref_record_id=42)
    report(path, payload={"questions": ["不应显示的题目"], "gaps": "不完整报告"})
    state = follow(client, path)
    assert state["report_id"] == latest["id"]
    assert [q["prompt"] for q in state["questions"] if q["source"] == "report"] == [QUESTION]
    assert answer(client, path, previous).status_code == 409
    current = next(q for q in state["questions"] if q["source"] == "report")
    ok(client.delete(f"{path}/artifacts/{latest['id']}"))
    assert answer(client, path, current).status_code == 409
    restored = follow(client, path)
    assert restored["report_id"] == old["id"] and previous in restored["questions"]


def test_next_report_asks_only_new_questions_and_uses_only_authorized_text(client, path, services):
    search, model = services
    initial = report(path, [QUESTION, "还缺哪些记录？"])
    questions = [q for q in follow(client, path)["questions"] if q["source"] == "report"]
    ok(answer(client, path, questions[0], "未授权补充丁"))
    reviewed = "本轮只核对通知里写明的补发日期。"
    req = {"text": reviewed, "consent": False}
    assert client.post(f"{path}/analysis", json=req).status_code == 422
    search.assert_not_called()
    model.assert_not_called()
    new = "通知是何时收到的？"
    model.return_value = json.dumps({**REPORT, "questions": [QUESTION, new]})
    saved = ok(client.post(f"{path}/analysis", json={**req, "consent": True}))
    state = follow(client, path)
    assert saved["id"] != initial["id"] and state["report_id"] == saved["id"]
    assert [q["prompt"] for q in state["questions"] if q["source"] == "report"] == [new]
    assert answer(client, path, questions[1]).status_code == 409
    assert len(ok(client.get(f"{path}/artifacts"))) == 3
    for service in (search, model):
        service.assert_called_once()
        args = str(service.call_args)
        assert reviewed in args
        for private in ("未授权会话甲", "未授权摘要乙", "未授权事件丙", "未授权补充丁", QUESTION, REPORT["facts"]):
            assert private not in args


def test_model_questions_sanitized_before_persistence_and_display(client, path, services):
    _, model = services
    valid = [QUESTION, "乙" * 200, "何时收到回信？"]
    model.return_value = json.dumps({**REPORT, "questions": [
        "　 ", None, {}, "未知引用[2]", "《示范法》第一条如何规定？", "丙" * 201,
        "  " + QUESTION, QUESTION, *valid[1:], "第四条不应出现？",
    ]})
    saved = ok(client.post(f"{path}/analysis", json={"text": "已核对内容", "consent": True}))
    assert saved["payload"]["questions"] == valid
    assert [q["prompt"] for q in follow(client, path)["questions"] if q["source"] == "report"] == valid


def test_explicit_empty_questions_do_not_reuse_gaps_or_prior_questions(client, path, services):
    report(path, [QUESTION])
    _, model = services
    model.return_value = json.dumps({**REPORT, "questions": []})
    saved = ok(client.post(f"{path}/analysis", json={"text": "已核对内容", "consent": True}))
    assert saved["payload"]["questions"] == []
    state = follow(client, path)
    assert state["report_id"] == saved["id"]
    assert not any(q["source"] == "report" for q in state["questions"])
    assert {q["source"] for q in state["questions"]} == {"material", "case"}


def test_duplicate_progress_prompt_is_still_a_single_repeatable_question(client, path):
    progress = next(q for q in follow(client, path)["questions"] if q["key"].startswith("progress:"))
    report(path, [progress["prompt"]])
    state = follow(client, path)
    assert [q for q in state["questions"] if q["prompt"] == progress["prompt"]] == [progress]
    ok(answer(client, path, progress))
    assert progress in follow(client, path)["questions"]


@pytest.mark.parametrize("unsafe", [
    "请提供你的身份证号码。", "请告知电话号码。", "请填写详细住址。", "请留下联系方式。",
    "13800000001 是你的号码吗？", "110101199001010011 是你的证件号码吗？",
    "请到 https://example.invalid 填表。",
])
def test_private_prompts_are_not_saved_or_reused_from_old_reports(client, path, services, unsafe):
    old = {**REPORT, "gaps": unsafe, "sources": [LAW], "risk_level": "L3"}
    report(path, payload=old)
    assert unsafe not in str(follow(client, path)["questions"])
    _, model = services
    model.return_value = json.dumps({**REPORT, "questions": [unsafe, QUESTION]})
    saved = ok(client.post(f"{path}/analysis", json={"text": "已核对内容", "consent": True}))
    assert saved["payload"]["questions"] == [QUESTION]
    assert unsafe not in str(follow(client, path)["questions"])


@pytest.mark.parametrize("invalid", ["单条文本", {}, None, [0, "", "[1]"]])
def test_invalid_optional_questions_leave_valid_report_and_gaps_usable(client, path, services, invalid):
    _, model = services
    model.return_value = json.dumps({**REPORT, "questions": invalid})
    saved = ok(client.post(f"{path}/analysis", json={"text": "已核对内容", "consent": True}))
    assert not saved["payload"].get("questions")
    assert REPORT["gaps"] in str(follow(client, path)["questions"])


def test_questions_do_not_bypass_citation_verification(client, path, services):
    _, model = services
    model.return_value = json.dumps({**REPORT, "analysis": "超出检索结果[99]", "questions": [QUESTION]})
    assert client.post(f"{path}/analysis", json={"text": "已核对内容", "consent": True}).status_code == 422
    assert follow(client, path)["report_id"] is None
    assert not ok(client.get(f"{path}/artifacts"))
