"""离线产品验收。用内存表替代外部数据库，所有检索和模型调用均受控。"""
from __future__ import annotations

import json
import sqlite3
from unittest.mock import Mock

import pytest

from app.repositories import database as db
from app.repositories.sessions import SessionStore
from app.services import chat_service, rag
from app.services.citation_verify import verify_answer
from app.services.critic import CriticResult


@pytest.fixture
def hits():
    return [
        {
            "id": str(index),
            "doc_id": title,
            "title": title,
            "article": article,
            "category": "法律",
            "text": f"{title}的{article}示例文本",
            "score": 0.9,
        }
        for index, (title, article) in enumerate(
            [("甲示范法", "第一条"), ("乙示范法", "第二条"), ("丙示范法", "第一条")],
            start=1,
        )
    ]


@pytest.fixture
def sessions(monkeypatch):
    """保留真实的会话存取逻辑与 JSON 序列化，仅替换数据库访问。"""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.create_function("NOW", 0, lambda: "2026-01-01 00:00:00")
    conn.executescript("""
        CREATE TABLE sessions (id TEXT PRIMARY KEY, user_id INTEGER, title TEXT, updated_at TEXT);
        CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT,
                               content TEXT, meta_json TEXT);
        CREATE TABLE session_slots (session_id TEXT PRIMARY KEY, scene TEXT, slots_json TEXT);
    """)

    def query(sql, params=()):
        return [dict(row) for row in conn.execute(sql, params)]

    def query_one(sql, params=()):
        return next(iter(query(sql, params)), None)

    monkeypatch.setattr(db, "execute", conn.execute)
    monkeypatch.setattr(db, "query", query)
    monkeypatch.setattr(db, "query_one", query_one)
    try:
        yield SessionStore()
    finally:
        conn.close()


@pytest.fixture
def consultation(monkeypatch, sessions, hits):
    monkeypatch.setattr(chat_service.settings, "slot_guidance_enabled", True)
    answer = Mock(side_effect=lambda *a, **kw: rag.RagResult(answer="示例[1]", sources=hits[:1]))
    monkeypatch.setattr(chat_service, "answer", answer)
    return chat_service.ChatService(sessions), answer


@pytest.mark.parametrize(("scene", "message", "forbidden"), [
    ("劳动用工", "上班三个月了，合同没签，我怎么办？", "签订|入职多久|希望单位|怎样约定"),
    ("劳动用工", "上班两个月了，公司说不要我了，我签过劳动合同，想要补偿怎么办", "希望单位|怎样约定"),
    ("劳动用工", "我在公司上班快两年了，签过劳动合同，昨天被老板炒鱿鱼了怎么办", "入职多久|希望单位"),
    ("房屋租赁", "我有租房合同，退房后押金一直不给，想要回押金怎么办", "争议焦点|书面租赁"),
    ("房屋租赁", "退租后房东扣了我一半押金，签过书面租赁合同，理由是墙面脏", "原因吗|理由是什么"),
    ("房屋租赁", "我签了租房合同，房东说因为清洁费要扣押金，怎么办？", "原因吗|理由是什么"),
    ("婚姻家事", "我离婚两年了，孩子今年6岁，前夫不给抚养费怎么办", "未成年子女|哪一件事情"),
    ("婚姻家事", "我和前妻离婚了，女儿刚满5岁，我想探望她怎么办？", "未成年子女|哪一件事情"),
    ("交通事故", "我被车撞了，交警还没定责，我腿受伤了，对方没保险怎么办", "责任划分|人员伤亡"),
    ("交通事故", "我被追尾了，交警判对方全责，没人受伤怎么办", "责任划分|人员伤亡"),
    ("消费维权", "网购花了299块，有订单截图，我就是想把钱退回来，商家不肯怎么办", "怎么回复|希望如何处理"),
    ("消费维权", "我在网上买的鞋花了399元，有购物凭证，想退款但商家拒绝了", "怎么回复|提出了什么要求"),
    ("消费维权", "我买到假货花了120元，订单和付款记录都在，我只要退款怎么办", "提出了什么要求|保留凭证"),
    ("行政诉讼", "我昨天收到了行政处罚决定书，想撤销处罚怎么办", "什么时候收到|多久了"),
    ("行政诉讼", "我收到行政处罚决定书已经两周了，想申请复议怎么办", "什么时候收到|多久了"),
    ("合同纠纷", "我和对方签了买卖合同，有转账凭证，货款付清了他一直不发货怎么办", "违约大致情况|证据准备"),
    ("合同纠纷", "我装修合同签了，收了定金后对方不干活了，转账记录还在怎么办", "违约大致情况|证据准备"),
    ("合同纠纷", "甲方一直拖着不给尾款，我有装修合同和付款记录，怎么办？", "违约大致情况|证据准备"),
    ("婚姻家事", "我离婚了，我想分割共同财产怎么办？", "争议|孩子|子女"),
    ("房屋租赁", "我是房东，租客一直不交房租，我们签过合同，怎么办？", "押金|书面租赁"),
    ("消费维权", "我在网上买鞋花了199元，商家不给退钱，有小票怎么办", "怎么回复|希望如何处理"),
    ("劳动用工", "我在公司已经工作了3年，老板昨天让我滚，合同签了，怎么办？", "主要诉求|入职多久|合同类型"),
])
def test_conversation_does_not_request_stated_details(consultation, scene, message, forbidden):
    import re
    service, model = consultation
    model.side_effect = lambda *_: rag._unanswered("slow:unavailable", "暂时无法分析。")
    reply, sid, _ = service.ask(message, None, 1)
    assert reply.scene == scene
    assert not reply.waiting_for_slot, reply.answer
    assert not re.search(forbidden, reply.answer)
    assert reply.answer_sections[-1].kind in {"materials", "follow_up"}
    if reply.answer_sections[-1].kind == "follow_up":
        last, _, _ = chat_service.ChatService(service.sessions).ask("暂时不清楚。", sid, 1)
        assert message in model.call_args.args[0]
        assert last.answer_sections[-1].kind == "materials" and not last.sources


@pytest.mark.parametrize(("turns", "keyword"), [
    (["我签了租房合同，房东不退押金怎么办？", "因为墙面有划痕，他只退了一半", "要去哪里投诉？"], "租约"),
    (["我网购花了600元，有订单，想退款", "商家说得扣掉百分之二十", "能退吗？"], "售后"),
    (["我公司拖欠我三个月工资，没签劳动合同", "我没有工资条怎么办？"], "工资"),
    (["我上班三个月，劳动合同没签，公司辞退我了", "这跟合同有什么关系？"], "工作"),
    (["我上班三个月了，公司没签合同怎么办", "他们不肯签"], "入职"),
])
def test_short_follow_up_keeps_user_facts_when_model_offline(consultation, turns, keyword):
    service, model = consultation
    model.side_effect = lambda *_: rag._unanswered("slow:unavailable", "暂时无法分析。")
    sid = None
    for message in turns:
        reply, sid, _ = chat_service.ChatService(service.sessions).ask(message, sid, 1)
    assert all(turn in model.call_args.args[0] for turn in turns)
    assert reply.answer_sections[-1].kind == "materials"
    assert keyword in reply.answer and not reply.sources


def test_new_employer_does_not_inherit_old_insurance_record(consultation):
    service, _ = consultation
    _, sid, _ = service.ask("我去上班三个月，公司没给我交社保怎么办", None, 1)
    service.ask("B", sid, 1)
    reply, _, _ = service.ask("另外一家公司也没交社保怎么办？", sid, 1)
    assert reply.need_slots[0]["key"] == "insurance_record"


def test_rent_choice_does_not_ask_dispute_twice(consultation):
    service, model = consultation
    first, sid, _ = service.ask("我租房遇到纠纷，有书面租赁合同，怎么办？", None, 1)
    assert first.need_slots[0]["key"] == "deposit"
    last, _, _ = service.ask("B. 押金被部分扣除", sid, 1)
    assert not last.waiting_for_slot and "押金被部分扣除" in model.call_args.args[0]


def test_deduction_correction_replaces_every_amount(consultation, monkeypatch):
    from app.services import personal_matter
    service, model = consultation
    monkeypatch.setattr(personal_matter, "get_session_store", lambda: service.sessions)
    model.side_effect = lambda *_: rag._unanswered("slow:unavailable", "暂时无法分析。")
    _, sid, _ = service.ask("公司约定月薪6500，工资只发了3300怎么办？", None, 1)
    service.ask("A", sid, 1)
    for msg in ("更正一下，实际到账是4200元", "那我应该怎么核对？"):
        reply, _, _ = service.ask(msg, sid, 1)
        assert "2300" in reply.answer and "3200" not in reply.answer
        assert "3300" not in model.call_args.args[0]
    preview = personal_matter.preview(1, sid)
    assert preview.meta.monthly_wage == "6500"
    assert "4200" in preview.meta.summary and "3300" not in preview.meta.summary
    assert "金额已更正" in preview.meta.summary
    assert "3300" in service.sessions.messages(sid, 1)[0]["content"]


@pytest.mark.parametrize("message", [
    "公司上月工资6000元，只发了3000，怎么办？",
    "公司两个月工资合计9000元，只给了1000元，怎么办？",
    "公司两个月工资9000元，只给了1000元，怎么办？",
])
def test_period_payment_is_not_monthly_rate(consultation, message):
    from app.services import slots
    service, _ = consultation
    reply, sid, _ = service.ask(message, None, 1)
    facts = slots.get_session_slots(sid)["slots"]
    assert not ({"monthly_wage", "pay_rate"} & facts.keys())
    assert "相差" not in reply.answer


def test_comma_in_wage_is_not_a_separator_between_facts(consultation):
    service, model = consultation
    _, sid, _ = service.ask("公司约定月薪7,200，工资只发了3100元，怎么办？", None, 1)
    service.ask("A", sid, 1)
    assert "monthly_wage: 7,200" in model.call_args.args[0]


def test_complaint_followup_still_answers_user_when_guide_present(consultation, hits):
    from app.schemas.chat import AnswerSectionOut
    service, model = consultation
    model.side_effect = lambda *_: rag.RagResult(
        mode="slow", answer="核对租约[1]。", routed_reason="slow:verified_guide",
        answer_sections=[AnswerSectionOut(kind="guide", text="核对租约[1]。")],
        sources=hits[:1],
    )
    _, sid, _ = service.ask("我签了租房合同，房东不退押金怎么办？", None, 1)
    reply, _, _ = service.ask("要去哪里投诉？", sid, 1)
    assert "受理" in reply.answer and "核对租约[1]" in reply.answer and reply.sources == hits[:1]


@pytest.mark.parametrize(("text", "title"), [
    ("我在公司上班快两年了，签过劳动合同，昨天被老板炒鱿鱼了怎么办", "劳动用工 · 劳动关系解除"),
    ("上班三个月了，合同没签，我怎么办？", "劳动用工 · 未签劳动合同"),
    ("我离婚了，我想分割共同财产怎么办？", "婚姻家事 · 财产分割"),
    ("我和前妻离婚了，女儿刚满5岁，我想探望她怎么办？", "婚姻家事 · 子女探望"),
    ("网购花了299块，有订单截图，我就是想把钱退回来，商家不肯怎么办", "消费维权 · 退货退款"),
])
def test_preview_title_reflects_specific_dispute(consultation, monkeypatch, text, title):
    from app.services import personal_matter
    service, _ = consultation
    monkeypatch.setattr(personal_matter, "get_session_store", lambda: service.sessions)
    _, sid, _ = service.ask(text, None, 1)
    assert personal_matter.preview(1, sid).title == title


def test_receipt_after_request_does_not_switch_to_traffic(consultation, monkeypatch):
    from app.services import personal_matter
    service, model = consultation
    monkeypatch.setattr(personal_matter, "get_session_store", lambda: service.sessions)
    question = "我网购花了500元，有交易记录，买到假货怎么办？"
    first, sid, _ = service.ask(question, None, 1)
    assert first.need_slots[0]["key"] == "demand"
    reply, _, _ = service.ask("我只要赔偿", sid, 1)
    assert reply.scene == "消费维权" and not reply.waiting_for_slot
    assert question in model.call_args.args[0]
    assert personal_matter.preview(1, sid).meta.claims == "我只要赔偿"


@pytest.mark.parametrize("question", [
    "劳动合同法第三十九条是什么？",
    "《劳动合同法》第39条原文",
    "什么是劳动合同？",
    "加班费怎么计算？",
])
def test_lookup_does_not_require_a_personal_case(consultation, question):
    service, answer = consultation
    result, _, _ = service.ask(question, None, 1)
    assert not result.waiting_for_slot
    assert not result.need_slots
    answer.assert_called_once()


@pytest.mark.parametrize("fact", ["已经签了劳动合同", "没签劳动合同"])
def test_explicit_contract_fact_is_not_asked_again(consultation, fact):
    service, _ = consultation
    result, _, _ = service.ask(f"公司拖欠工资两个月，{fact}，怎么维权？", None, 1)
    assert all(slot["key"] != "has_contract" for slot in result.need_slots)
    assert "是否签订了书面劳动合同" not in result.answer


def test_skip_after_reopening_preserves_the_original_question(consultation, sessions):
    service, answer = consultation
    question = "公司拖欠我工资，该怎么办？"
    prompt, sid, _ = service.ask(question, None, 1)
    assert prompt.waiting_for_slot
    answer.assert_not_called()
    saved = sessions.messages(sid, 1)[-1]["metadata"]
    assert saved["waiting_for_slot"] is True
    assert saved["need_slots"] == prompt.need_slots
    assert saved["scene"] == "劳动用工"

    reopened = chat_service.ChatService(SessionStore())
    response, same_sid, _ = reopened.ask("请根据已有信息直接分析", sid, 1, skip_slots=True)
    assert same_sid == sid
    assert not response.waiting_for_slot
    answer.assert_called_once()
    assert "公司拖欠我工资" in answer.call_args.args[0]


def test_old_pay_dispute_resumes_after_goal_and_model_outage(sessions, monkeypatch):
    from app.services import slots, personal_matter
    question = "老板说一个月7600，结果扣除工资，到手4200怎么办"
    sid = sessions.create(1, first_message=question)
    for message, prompt in [(question, "是否签订了书面劳动合同？"), ("A. 已签订书面劳动合同", "大概入职多久了？"),
                            ("刚上一个月", "主要诉求是什么？")]:
        sessions.append(sid, "user", message, 1)
        sessions.append(sid, "assistant", prompt, 1)
    slots.save_session_slots(sid, "劳动用工", {"has_contract": "已签订书面劳动合同", "hire_date": "刚上一个月",
                                                "_waiting": True, "_start": 0})
    monkeypatch.setattr(chat_service.settings, "slot_guidance_enabled", True)
    monkeypatch.setattr(personal_matter, "get_session_store", lambda: sessions)
    store = Mock()
    store.search_with_cases.return_value = ([dict(title="示例法", article="第一条", text="第一条 示例内容。")], [])
    monkeypatch.setattr(rag, "get_store", lambda: store)
    monkeypatch.setattr(rag, "chat", Mock(side_effect=RuntimeError("offline")))
    service = chat_service.ChatService(sessions)
    reply = service.ask("把我工资正常发给我", sid, 1)[0]
    assert reply.need_slots[0]["key"] == "pay_reason" and "3400" in reply.answer
    result = service.ask("A", sid, 1)[0]
    assert not result.waiting_for_slot and "计薪起止日" in result.answer and not result.sources
    assert "主要诉求" not in result.answer and "刚上一个月" in store.search_with_cases.call_args.args[0]
    saved = personal_matter.preview(1, sid)
    assert "把我工资正常发给我" == saved.meta.claims
    assert "刚上一个月" in saved.meta.summary and "扣款" in saved.title
    assert "3400" not in saved.meta.claims and "加班" not in saved.meta.claims


@pytest.mark.parametrize(("body", "expected", "ids"), [
    ("甲[3]乙[1]丙[3]", "甲[1]乙[2]丙[1]", ["3", "1"]),
    ("甲[2]", "甲[1]", ["2"]),
    ("甲[2][3]乙[1]", "甲[1][2]乙[3]", ["2", "3", "1"]),
])
def test_clickable_citation_numbers_match_the_returned_sources(hits, body, expected, ids):
    checked = verify_answer(body, hits)
    assert checked.answer == expected
    assert [source["id"] for source in checked.sources] == ids


@pytest.mark.parametrize("body", ["没有标注来源", "只有失效编号[9]"])
def test_no_implied_citations_from_unreferenced_hits(hits, body):
    checked = verify_answer(body, hits)
    assert checked.sources == []
    assert "[9]" not in checked.answer


def test_article_number_cannot_be_borrowed_from_another_law(hits):
    checked = verify_answer("参见《甲示范法》第二条。", hits)
    assert not checked.ok
    assert "《甲示范法》第二条" not in checked.answer


def test_adjacent_citation_cannot_point_to_same_article_in_another_law(hits):
    checked = verify_answer("参见《甲示范法》第一条[3]。", hits)
    # 指向丙法第一条的错误编号可以剔除，也可以明确地改成甲法第一条。
    if checked.sources:
        assert [source["id"] for source in checked.sources] == ["1"]
        assert "[1]" in checked.answer
    else:
        assert "[" not in checked.answer


def test_critic_revision_uses_original_hit_ids_before_renumbering(monkeypatch, hits):
    store = Mock()
    store.search_with_cases.return_value = hits, []
    monkeypatch.setattr(rag, "get_store", lambda: store)
    def plan(*numbers):
        return json.dumps({"claims": [
            {"source": n, "quote": "示例文本", "text": f"示例文本用来核对{label}"}
            for n, label in zip(numbers, "甲乙丙")
        ]})

    monkeypatch.setattr(rag, "chat", Mock(return_value=plan(3)))
    critic = Mock(return_value=CriticResult(revised_answer=plan(2, 3, 2)))
    monkeypatch.setattr(rag, "self_critic", critic)
    result = rag.answer_slow("请对照示例文本")
    assert json.loads(critic.call_args.args[0])["claims"][0]["source"] == 3
    assert rag._extract_citations(result.answer) == [1, 2]
    assert "乙示范法的第二条示例文本[1]。\n\n丙示范法的第一条示例文本[2]。\n\n乙示范法的第二条示例文本[1]。" in result.answer
    assert [source["id"] for source in result.sources] == ["2", "3"]


def test_no_retrieval_hit_returns_without_calling_the_model(monkeypatch):
    store = Mock()
    store.search_with_cases.return_value = [], []
    model = Mock(return_value="模型不应该被调用")
    monkeypatch.setattr(rag, "get_store", lambda: store)
    monkeypatch.setattr(rag, "chat", model)
    result = rag.answer_slow("请查询示范法原文")
    model.assert_not_called()
    assert not result.sources
    assert "依据" in result.answer and "无法" in result.answer


def test_reopened_response_keeps_evidence_and_user_isolation(consultation, sessions, hits):
    service, _ = consultation
    result, sid, mid = service.ask("请查询示范法第一条", None, 1)
    reopened = SessionStore()
    assert reopened.messages(sid, 2) == []
    item = reopened.messages(sid, 1)[-1]
    assert item["id"] == mid
    assert item["content"] == result.answer
    assert item["metadata"]["sources"] == hits[:1]
    assert item["metadata"]["risk_level"] == result.risk_level
    assert item["metadata"]["mode"] == result.mode


def test_legacy_and_new_messages_can_coexist(sessions, hits):
    sid = sessions.create(1)
    db.execute("INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
               (sid, "assistant", "旧回答"))
    metadata = {"sources": hits[1:], "scene": "劳动用工", "risk_level": "L2"}
    sessions.append(sid, "assistant", "新回答[1][2]", 1, metadata=metadata)
    old, new = sessions.messages(sid, 1)
    assert old["content"] == "旧回答" and not old.get("metadata")
    assert new["metadata"] == metadata


@pytest.fixture
def family_consultation(monkeypatch, sessions):
    """用选编原文及隔离的版本记录验证分段、主题匹配和引用顺序。"""
    from app.services import article_selection, law_validity
    title = "中华人民共和国民法典"
    texts = [
        "第一千零七十六条 夫妻双方自愿离婚的，应当签订书面离婚协议，并亲自到婚姻登记机关申请离婚登记。离婚协议应当载明双方自愿离婚的意思表示和对子女抚养、财产以及债务处理等事项协商一致的意见。",
        "第一千零七十九条 夫妻一方要求离婚的，可以由有关组织进行调解或者直接向人民法院提起离婚诉讼。人民法院审理离婚案件，应当进行调解；如果感情确已破裂，调解无效的，应当准予离婚。有下列情形之一，调解无效的，应当准予离婚：（一）重婚或者与他人同居；（二）实施家庭暴力或者虐待、遗弃家庭成员；（三）有赌博、吸毒等恶习屡教不改；（四）因感情不和分居满二年；（五）其他导致夫妻感情破裂的情形。一方被宣告失踪，另一方提起离婚诉讼的，应当准予离婚。经人民法院判决不准离婚后，双方又分居满一年，一方再次提起离婚诉讼的，应当准予离婚。",
        "第一千零九十二条 夫妻一方隐藏、转移、变卖、毁损、挥霍夫妻共同财产，或者伪造夫妻共同债务企图侵占另一方财产的，在离婚分割夫妻共同财产时，对该方可以少分或者不分。离婚后，另一方发现有上述行为的，可以向人民法院提起诉讼，请求再次分割夫妻共同财产。",
    ]
    rows = [dict(id=str(i), doc_id=title, title=title, category="法律", article=t.split(" ")[0],
                 text=t, score=1.0) for i, t in enumerate(texts)]
    record = law_validity.Review("a" * 32, "法律", law_validity.today(), law_validity.today(),
                                 {h["article"]: h["text"] for h in rows})
    monkeypatch.setattr(law_validity, "_reviews", lambda _: {title: record})
    monkeypatch.setattr(article_selection, "_snapshot", lambda _: {(title, k, v) for k, v in record.articles.items()})
    monkeypatch.setattr(chat_service.settings, "slot_guidance_enabled", True)
    monkeypatch.setattr(chat_service.settings, "critic_enabled", False)

    class Store:
        def search_with_cases(self, *args, **kwargs):
            return [], []

        def guide_articles(self, keys):
            return [r for r in reversed(rows) if (title, r["article"]) in keys]

    monkeypatch.setattr(rag, "get_store", Store)
    monkeypatch.setattr(rag, "chat", Mock(side_effect=AssertionError("不应依赖模型生成")))
    return chat_service.ChatService(sessions), rows


@pytest.mark.parametrize("message", [
    "我想跟丈夫离婚，他没跟我商量就把银行卡的钱全花光了，怎么办？",
    "我爱人刷光了我卡上的余额，我打算离婚，应该从哪儿开始？",
    "我和妻子有未成年子女，存款被她用完了。我想离婚，怎么走流程？",
])
def test_divorce_and_money_answer_before_intake(family_consultation, message):
    service, _ = family_consultation
    reply, sid, _ = service.ask(message, None, 1)
    assert not reply.waiting_for_slot and reply.scene == "婚姻家事"
    assert [h["article"] for h in reply.sources] == ["第一千零七十六条", "第一千零七十九条"]
    main = [s for s in reply.answer_sections if s.kind == "guide"]
    assert "婚姻登记机关" in main[0].text and main[0].source_refs == [1]
    assert "人民法院" in main[1].text and main[1].source_refs == [2]
    assert "流水" in reply.answer and "来源" in reply.answer
    assert "双方已达成一致" not in reply.answer
    if "未成年子女" in message:
        assert "照顾" in reply.answer and "探望" in reply.answer
    assert sum(s.kind == "follow_up" for s in reply.answer_sections) == 1
    follow, _, _ = service.ask("流水显示转给亲戚了，对方也不同意离婚", sid, 1)
    assert "第一千零九十二条" in [h["article"] for h in follow.sources]
    assert "电子回单" in follow.answer and "无法承诺追回" in follow.answer
    assert "你查过流水吗" not in follow.answer and "双方都愿意离婚" not in follow.answer


def test_divorce_does_not_cite_modified_copy(family_consultation):
    service, rows = family_consultation
    for h in rows:
        h["text"] += "版本不同。"
    reply, _, _ = service.ask("我想离婚，另一方不同意怎么办？", None, 1)
    assert not reply.sources and "可以向人民法院提起离婚诉讼" not in reply.answer


@pytest.mark.parametrize("message", [
    "我和丈夫没领证，想离婚要怎么做？",
    "我已经离婚了，前妻不给孩子抚养费怎么办？",
    "妻子怀孕了，我想离婚怎么办？",
    "我想查《民法典》第一千零八十六条原文",
])
def test_divorce_guidance_not_applied_outside_scope(family_consultation, message):
    service, _ = family_consultation
    reply, _, _ = service.ask(message, None, 1)
    assert not reply.sources and "双方都愿意离婚" not in reply.answer


@pytest.mark.parametrize(("question", "scene", "article"), [
    ("供货合同签好后对方一直不发货怎么办？", "合同纠纷", "第五百七十七条"),
    ("我骑车被撞了，休息两周少拿的工资怎么举证？", "交通事故", "第七条"),
    ("我网购的耳机坏了，能退货吗？", "消费维权", "第二十四条"),
    ("我在工厂上班，不给签劳动合同，怎么办？", "劳动用工", "第十条"),
    ("我已申请政府信息公开，多久能收到答复？", "行政诉讼", "第三十三条"),
    ("房东说电线老化我早就知道，能不能解除租约？", "房屋租赁", "第七百三十一条"),
])
def test_specific_issue_is_not_blocked_by_generic_intake(consultation, question, scene, article):
    from app.services.reading_guides import guide_targets
    service, answer = consultation
    reply, _, _ = service.ask(question, None, 1)
    assert not reply.need_slots and reply.scene == scene
    assert article in [key[1] for key in guide_targets(answer.call_args.args[0])]
