"""用虚构发布页检查选编、条号和检索提示，不下载法律材料。"""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import legal_topics
from app.services.bm25_index import Bm25Index
from app.services.rerank import _heuristic_rerank


HTML = """<script>第一条 不能引用。</script>
<p><strong>第一条</strong> 甲方登记交接记录。</p><p>双方核对时间。</p>
<div>第二分编 示例</div>
<p>第二条&nbsp;乙方核对封签编号。</p><style>文字</style>"""
TEXT = "第一条 甲方登记交接记录。双方核对时间。"
ITEM = {"category": "法律", "title": "甲示例法", "url": "https://example.invalid",
        "count": 2, "ranges": "1", "sha256": sha256((TEXT + "\n").encode()).hexdigest()}


@pytest.fixture
def tool(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import public_laws
    return public_laws


def test_official_text_comparison_rejects_changed_wording(tool, tmp_path):
    from docx import Document

    directory = tmp_path / "library"
    tool.build(directory, [ITEM], lambda _: HTML)
    doc = Document()
    first = doc.add_paragraph(TEXT)
    doc.add_paragraph("第二条 核对时间。")
    file = tmp_path / (ITEM["title"] + ".docx")
    doc.save(file)
    tool.compare_official(directory, [ITEM], tmp_path)
    first.text = TEXT.replace("登记", "拒绝登记")
    doc.save(file)
    with pytest.raises(ValueError, match="不一致"):
        tool.compare_official(directory, [ITEM], tmp_path)


def test_selection_keeps_following_paragraph_and_excludes_next_heading(tool, tmp_path):
    directory = tmp_path / "library"
    assert tool.build(directory, [ITEM], lambda _: HTML) == 1
    assert tool.check(directory, [ITEM]) == 1
    with pytest.raises(FileExistsError):
        tool.build(directory, [ITEM], lambda _: HTML)
    row = dict(title=ITEM["title"], article="第一条", text=TEXT)
    store = SimpleNamespace(_metas=[row])
    tool.verify_index(store, directory, [ITEM])
    row["text"] = "其他来源"
    with pytest.raises(ValueError):
        tool.verify_index(store, directory, [ITEM])
    (directory / "extra.txt").write_text("多余文件", encoding="utf8")
    with pytest.raises(ValueError):
        tool.check(directory, [ITEM])


@pytest.mark.parametrize("bad", [
    HTML.replace("第二条", "第三条"),
    HTML.replace("登记", "拒绝登记"),
    HTML.replace("核对时间。", "核对时间"),
    HTML + "<p>第一条 重复正文。</p>",
])
def test_never_publish_incomplete_or_changed_sections(tool, tmp_path, bad):
    out = tmp_path / "library"
    with pytest.raises(ValueError):
        tool.build(out, [ITEM], lambda _: bad)
    assert not out.exists()


@pytest.mark.parametrize("name", ["..", "../其他", "其他/文档", "X:\\外部"])
def test_paths_remain_in_library(tool, name):
    with pytest.raises(ValueError):
        tool.relative_path({**ITEM, "category": name})


@pytest.fixture
def tagged(monkeypatch):
    entry = {"sha256": sha256(TEXT.encode()).hexdigest(), "terms": "移交清册 交接手续"}
    monkeypatch.setattr(legal_topics, "_catalog", lambda: {"甲示例法": {"第一条": entry}})
    return dict(id="a", doc_id="a", title="甲示例法", category="法律", text=TEXT, article="第一条")


def test_search_terms_never_change_displayed_text(tagged):
    row = tagged
    plain = {**row, "id": "b", "doc_id": "b", "text": "第一条 乙方应当签收。"}
    fillers = [{**plain, "id": str(k), "text": f"封存档案{k}"} for k in range(6)]
    rows = [plain, row, *fillers]
    index = Bm25Index([r["id"] for r in rows], rows)
    question = "在哪里可以查询移交清册？"
    hits = index.search(question)
    assert hits[0]["id"] == "a" and hits[0]["text"] == TEXT
    assert "移交清册" in legal_topics.search_text(row["title"], row["article"], row["text"])
    assert _heuristic_rerank(question, [plain, row], 1)[0]["id"] == "a"
    assert _heuristic_rerank("甲示例法第二条的移交清册", [
        row, {**plain, "article": "第二条", "match": "article"},
    ], 1)[0]["id"] == "b"


def test_untagged_pool_keeps_original_fusion_order(tagged):
    first = {**tagged, "text": "移交。", "rrf_score": 0.025}
    second = {**tagged, "text": "调取移交清册。", "rrf_score": 0.02}
    rows = _heuristic_rerank("去哪里查移交清册", [first, second], 2)
    assert [r["rerank_score"] for r in rows] == [0.25, 0.2]


def test_topic_cannot_transfer_to_another_version_or_authority(tagged):
    assert not legal_topics.topics("乙示例法", "第一条", TEXT)
    assert not legal_topics.topics("甲示例法", "第二条", TEXT)
    assert not legal_topics.topics("甲示例法", "第一条", TEXT + "修改。")


def test_catalog_does_not_bind_to_test_question_ids(tool):
    import json

    catalog = json.loads(tool.CATALOG.read_text(encoding="utf-8"))
    topics = json.loads(tool.CATALOG.with_name("article_topics.json").read_text(encoding="utf-8"))
    assert len(catalog) == len({item["title"] for item in catalog})
    assert topics.keys() <= {item["title"] for item in catalog}
    for title, labels in topics.items():
        for article, row in labels.items():
            assert tool.article_key(article)
            assert set(row) == {"sha256", "terms"} and len(row["sha256"]) == 64
            assert all(1 < len(word) <= 16 for word in row["terms"].split())
