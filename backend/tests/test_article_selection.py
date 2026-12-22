"""仅用虚构材料核对公开选编的选条、原文还原和拒答边界。"""
from hashlib import sha256
import json
from unittest.mock import Mock

import pytest

from app.core.config import settings
from app.services import article_selection as selection, rag


@pytest.fixture
def library(monkeypatch, tmp_path):
    folder = tmp_path / "法律"
    folder.mkdir()
    catalog = tmp_path / "configs"
    catalog.mkdir()
    title = "甲交接法"
    lines = [
        "第一条 交接清单需要核对。发现清单缺页时，暂停交接；补齐后再交接。",
        "第二条 交接清单按第一条核对。",
        "第三条 对方提出的意见需要登记。",
    ]
    path = folder / f"{title}.md"
    path.write_bytes(("\n\n".join(lines) + "\n").encode())
    item = {"title": title, "category": "法律", "sha256": sha256(path.read_bytes()).hexdigest()}
    (catalog / "public_laws.json").write_text(json.dumps([item]), encoding="utf8")
    monkeypatch.setattr(selection, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(settings, "kb_source_dir", tmp_path)
    monkeypatch.setattr(settings, "critic_enabled", False)
    monkeypatch.setattr(settings, "context_snip_chars", 420)
    rows = [dict(id=str(i), doc_id="甲", title=title, text=line, article=line.split()[0],
                 category="法律", score=1) for i, line in enumerate(lines)]
    store = Mock()
    store.search_with_cases.return_value = (rows, [])
    monkeypatch.setattr(rag, "get_store", lambda: store)
    return rows, path


def ask(sources, question="如何核对交接清单？", **more):
    data = {"sources": sources, **more}
    return rag.answer_slow(question, generate=Mock(return_value=json.dumps(data)))


def test_two_complete_articles_keep_qualifiers_and_reference_order(library):
    result = ask([2, 1], missing="用工")
    assert [r["article"] for r in result.sources] == ["第二条", "第一条"]
    assert "第二条 交接清单按第一条核对[1]。" in result.answer
    assert "发现清单缺页时，暂停交接[2]；补齐后再交接[2]。" in result.answer
    assert "未逐一核实" in result.answer and "适用的法规版本" in result.answer
    assert "还需核对" not in result.answer and result.confidence != "high"


@pytest.mark.parametrize("numbers", [[True], [1.0], ["1"], [0], [-1], [4], [1, 1], [1, 2, 3], [1, 3]])
def test_invalid_or_irrelevant_material_rejects_every_selection(library, numbers):
    result = ask(numbers)
    assert not result.sources and result.routed_reason == "slow:unverified"


def test_no_free_text_or_private_info_can_be_injected(library):
    assert not ask([1], text="无需履行约定").sources
    result = ask([1], missing="请提供身份证号")
    assert result.sources and "身份证" not in result.answer
    result = ask([], "合同约定中如何核对交接清单？", missing="约定")
    assert not result.sources and "书面记录" in result.answer
    assert result.confidence == "low"


def test_common_words_are_insufficient_for_a_whole_article(library):
    assert not ask([3], "对方提出的假期该怎样计算？").sources


def test_numbering_follows_explicit_user_target(library):
    result = ask([1], "《甲交接法》第二条如何核对交接清单？")
    assert [r["article"] for r in result.sources] == ["第二条"]
    assert not ask([1], "《甲交接法》第四条如何核对交接清单？").sources
    assert not ask([1], "《甲交接法》第一条和第二条如何核对交接清单？").sources


@pytest.mark.parametrize("issue", ["modified", "other_title", "unseen", "critic", "different_file", "repealed"])
def test_selection_needs_exact_visible_snapshot_and_eligible_status(library, monkeypatch, issue):
    rows, path = library
    if issue == "modified":
        rows[0]["text"] += "补充。"
    elif issue == "other_title":
        rows[0]["title"] = "乙交接法"
    elif issue == "unseen":
        monkeypatch.setattr(settings, "context_snip_chars", 12)
    elif issue == "critic":
        monkeypatch.setattr(settings, "critic_enabled", True)
    elif issue == "different_file":
        path.write_text("第一条 交接清单。", encoding="utf8")
    else:
        rows[0]["effective_status"] = "已废止"
        del rows[1:]
    result = ask([1])
    assert not result.sources and result.confidence == "low"


@pytest.mark.parametrize("question", ["想用旧版文件直接判断可以吗？", "没拿到协议，能算出具体金额吗？"])
def test_missing_documents_ask_for_fact_without_generation(library, question):
    generate = Mock()
    result = rag.answer_slow(question, generate=generate)
    generate.assert_not_called()
    assert not result.sources and result.answer.endswith("？")
    assert result.routed_reason == "slow:insufficient"
