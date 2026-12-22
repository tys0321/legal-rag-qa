"""使用虚构的 capture 输出，验证两轮回答的可比性与摘要范围。"""
from copy import deepcopy
import json
from pathlib import Path

import pytest


@pytest.fixture
def tool(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import compare_answer_runs
    return compare_answer_runs


@pytest.fixture
def samples():
    return [
        {"id": f"demo-{i}", "scene": "虚构场景", "question": f"私有问题{i}", "model": "mock",
         "answer": "私有回答", "sources": [], "issues": [], "route": "slow:" + reason}
        for i, reason in enumerate(("unverified", "insufficient", "no_hit", "unknown"))
    ]


def test_compare_by_id_summarizes_issues_per_case_and_excludes_raw_text(tool, samples):
    samples[0]["issues"] = ["bad_source", "bad_source", "critic_error:私有详情"]
    after = deepcopy(samples)
    after[0].update(route="slow:hybrid+rerank+verify", answer="私有分析[1]。另见[1]。",
                    sources=[{"title": "私有标题", "text": "私有原文"}], issues=[])
    after[2]["answer"] = "私有新回复"
    result = tool.compare(samples, after[::-1])
    assert result["samples"] == 4
    assert result["before"]["states"] == {
        "cited": 0, "unverified": 1, "insufficient": 1, "no_hit": 1, "invalid_citations": 0, "other": 1,
    }
    assert result["before"]["issues"] == {"bad_source": 1, "other_issue": 1}
    assert result["after"]["states"]["cited"] == 1
    assert [item["id"] for item in result["changes"]] == ["demo-0", "demo-2"]
    assert result["changes"][0]["sources_changed"] and result["changes"][1]["answer_changed"]
    assert "私有" not in json.dumps(result, ensure_ascii=False)
    assert "人工复核" in result["note"]


@pytest.mark.parametrize("answer", ["无标号", "越界[0]", "部分越界[1][2]"])
def test_invalid_numbers_do_not_count_as_cited(tool, samples, answer):
    samples[0].update(answer=answer, route="slow:hybrid+rerank+verify",
                      sources=[{"title": "虚构", "text": "摘录"}])
    result = tool.compare(samples, samples[::-1])
    assert not result["changes"]
    assert result["after"]["states"]["invalid_citations"] == 1
    assert result["after"]["states"]["cited"] == 0


@pytest.mark.parametrize("key", ["question", "scene", "model", "id", "issues", "duplicate", "missing", "mixed"])
def test_incompatible_runs_fail(tool, samples, key):
    after = deepcopy(samples)
    if key == "duplicate":
        after.append(after[0])
    elif key == "missing":
        after.pop()
    elif key == "model":
        for row in after:
            row[key] = "another"
    elif key == "mixed":
        after[0]["model"] = "another"
    else:
        after[0][key] = "changed"
    with pytest.raises(ValueError):
        tool.compare(samples, after)


def test_cli_rejects_partial_runs_and_never_overwrites(tool, samples, tmp_path, monkeypatch):
    before, after, out = (tmp_path / name for name in ("a.json", "b.json", "report.json"))
    tool.save(before, samples)
    tool.save(after, samples)
    argv = ["compare", "--before", str(before), "--after", str(after), "--out", str(out)]
    monkeypatch.setattr("sys.argv", argv)
    tool.main()
    original = out.read_bytes()
    assert tool.load(out)["changes"] == []
    with pytest.raises(SystemExit) as exc:
        tool.main()
    assert exc.value.code == 2 and out.read_bytes() == original
    partial = tmp_path / "b.partial.json"
    tool.save(partial, samples)
    bad = tmp_path / "invalid.json"
    monkeypatch.setattr("sys.argv", [*argv[:4], str(partial), "--out", str(bad)])
    with pytest.raises(SystemExit) as exc:
        tool.main()
    assert exc.value.code == 2 and not bad.exists()
