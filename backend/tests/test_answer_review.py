"""在本地模拟两位审核者，不发送模拟题或调用模型。"""
from copy import deepcopy
from pathlib import Path

import pytest


@pytest.fixture
def review(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import review_answers
    return review_answers


@pytest.fixture
def samples(review):
    return review.load(review.QUESTIONS.with_name("answer_review_demo.json"))


def marks(review, samples, reviewer):
    packet = review.packet(samples)
    values = {}
    for i, case in enumerate(packet["cases"]):
        for key, kind in review.fields(case, i):
            values[key] = {"response": "answer", "claim": "neutral", "note": "模拟核查记录"}.get(kind, "yes")
    return {"batch": packet["batch"], "reviewer": reviewer, "marks": values}


def test_question_bank_is_distinct_from_retrieval_set(review):
    questions = review.load(review.QUESTIONS)
    retrieval = review.load(review.QUESTIONS.with_name("eval_set_7scenes.json"))["items"]
    assert len({q["question"] for q in questions}) == len({q["id"] for q in questions}) == 14
    assert not {q["question"] for q in questions}.intersection(q["question"] for q in retrieval)
    assert {q["scene"] for q in questions} == {q["scene"] for q in retrieval}


def test_packet_is_blind_and_escapes_executable_markup(review, samples):
    samples[0].update(model="private-model", user_id="private-user", route="private-route")
    samples[0]["sources"][0]["doc_id"] = "private-path"
    samples[0]["answer"] = "</script><script>run()</script>[1]。"
    html = review.render(review.packet(samples))
    assert "private-" not in html and "demo-01" not in html
    assert "</script><script>run()" not in html
    assert "\\u003c/script>" in html


def test_report_keeps_unresolved_references_and_identifies_disagreements(review, samples):
    a, b = (marks(review, samples, name) for name in ("A", "B"))
    for r in (a, b):
        r["marks"]["q0.s1"] = "missing"
        r["marks"]["q1.s0.r1.version"] = "unclear"
        r["marks"]["q2"] = "appropriate_refusal"
    a["marks"]["q0.s0.r0.conditions"] = "no"
    result = review.score(samples, a, b)
    overall = result["overall"]
    assert (overall["samples"], overall["citations"], overall["correct"]) == (3, 3, 1)
    assert overall["confirmed_citation_rate"] == 0.3333
    assert (overall["unresolved"], overall["disagreements"], overall["missing"]) == (2, 1, 1)
    assert result["by_scene"]["模拟办事"]["confirmed_citation_rate"] is None
    assert result["by_scene"]["模拟合同"]["appropriate_refusal_rate"] is None
    assert overall["appropriate_refusal_rate"] == 1
    assert [row["id"] for row in result["follow_up"]] == ["demo-01", "demo-02"]


def test_invalid_numbers_never_pass_and_repeated_refs_count_per_occurrence(review, samples):
    samples = samples[:1]
    samples[0]["answer"] = "甲[1]。乙[1]。丙[0][2]。"
    a, b = (marks(review, samples, name) for name in ("A", "B"))
    result = review.score(samples, a, b)["overall"]
    assert (result["citations"], result["correct"], result["invalid_numbers"]) == (4, 2, 2)


@pytest.mark.parametrize("error", ["stale", "same", "missing", "unknown", "empty", "unsupported", "duplicate"])
def test_invalid_inputs_fail_closed(review, samples, error):
    a = marks(review, samples, "A")
    b = deepcopy(a)
    b["reviewer"] = "B"
    if error == "stale":
        samples[0]["sources"][0]["text"] += "新版"
    elif error == "same":
        b["reviewer"] = " a "
    elif error == "missing":
        del b["marks"]["q0.s0.r0.version"]
    elif error == "unknown":
        b["marks"]["q2"] = "ok"
    elif error == "empty":
        b["marks"]["q0.note"] = " "
    elif error == "unsupported":
        b["marks"]["q0.s1"] = "covered"
    else:
        samples.append(samples[0])
    with pytest.raises(ValueError):
        review.score(samples, a, b)


def test_save_never_overwrites_an_earlier_batch(review, tmp_path):
    path = tmp_path / "batch.json"
    review.save(path, {"value": 1})
    with pytest.raises(FileExistsError):
        review.save(path, {"value": 2})
    assert review.load(path) == {"value": 1}


def test_live_capture_requires_explicit_flag(review, monkeypatch, tmp_path):
    monkeypatch.setattr("sys.argv", ["review", "capture", "--out", str(tmp_path / "batch.json")])
    with pytest.raises(SystemExit) as exc:
        review.main()
    assert exc.value.code == 2


def test_capture_uses_fresh_seed_store_and_excludes_non_public_paths(review, monkeypatch, tmp_path):
    from app.core.config import settings
    from app.services import ingest, lexical_kb, rag

    for name in ("kb_source_dir", "vector_store_dir", "rerank_mode", "critic_enabled"):
        monkeypatch.setattr(settings, name, getattr(settings, name))
    monkeypatch.setattr(settings, "deepseek_api_key", "fixture")
    monkeypatch.setattr(lexical_kb, "_CACHE", None)
    before = settings.vector_store_dir

    def build(path):
        assert path == review.ROOT / "data" / "kb" / "eval_core"
        assert settings.vector_store_dir != before and not list(settings.vector_store_dir.iterdir())
        return {"parsed_fail": 0, "chunks_added": 1}

    monkeypatch.setattr(ingest, "ingest_documents", build)
    monkeypatch.setattr(rag, "answer_slow", lambda question: rag.RagResult(answer="模拟拒答。"))
    path = tmp_path / "batch.json"
    review.capture(path)
    rows = review.load(path)
    assert len(rows) == 14 and all(not row["sources"] for row in rows)
    assert len(review.packet(rows)["cases"]) == 14
    control = tmp_path / "controls.json"
    review.capture(control, controls=True)
    controls = review.load(control)
    assert len(controls) == 3
    assert {r["id"] for r in controls}.isdisjoint(r["id"] for r in rows)
    common = tmp_path / "common.json"
    review.capture(common, common=True)
    questions = review.load(common)
    assert len(questions) == 35
    assert all("expected_laws" not in row for row in questions)


def test_capture_local_uses_loopback_only_and_keeps_final_content(review, monkeypatch):
    import httpx

    def get(url, **kwargs):
        assert url == "http://127.0.0.1:11434/api/tags" and kwargs["trust_env"] is False
        return httpx.Response(200, request=httpx.Request("GET", url), json={"models": [
            {"name": "local:8b"}, {"name": "remote", "remote_model": "other"}, {"name": "cloud:8b"},
        ]})

    result = {"response": "模拟回答", "thinking": "忽略"}

    def post(url, **kwargs):
        assert url == "http://127.0.0.1:11434/api/generate" and kwargs["trust_env"] is False
        assert "claims" in kwargs["json"]["format"]["properties"]
        assert kwargs["json"]["model"] == "local:8b" and "headers" not in kwargs
        return httpx.Response(200, request=httpx.Request("POST", url), json=result)

    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(httpx, "post", post)
    for model in ("not-installed", "remote", "cloud:8b"):
        with pytest.raises(ValueError):
            review.local_generator(model)
    generate = review.local_generator("local:8b")
    assert generate([], 0.2, 80) == "模拟回答"
    for invalid in ({"done_reason": "length"}, {"response": "<think>"}, {}):
        result = invalid
        with pytest.raises(ValueError):
            generate([], 0.2, 80)


def test_partial_capture_cannot_be_mistaken_for_full_batch(review, monkeypatch, tmp_path):
    import httpx
    from app.core.config import settings
    from app.services import ingest, lexical_kb, rag

    for name in ("kb_source_dir", "vector_store_dir", "rerank_mode", "critic_enabled"):
        monkeypatch.setattr(settings, name, getattr(settings, name))
    monkeypatch.setattr(settings, "deepseek_api_key", "")
    monkeypatch.setattr(lexical_kb, "load_docs", lambda force: [])
    monkeypatch.setattr(ingest, "ingest_documents", lambda _: {"parsed_fail": 0, "chunks_added": 1})
    monkeypatch.setattr(review, "local_generator", lambda model: model)
    first = review.load(review.QUESTIONS)[0]["question"]

    def answer(question, generate):
        assert generate == "local"
        if question == first:
            raise httpx.ReadTimeout("timeout")
        return rag.RagResult(answer="模拟拒答。")

    monkeypatch.setattr(rag, "answer_slow", answer)
    path = tmp_path / "answers.json"
    with pytest.raises(ValueError, match="生成失败"):
        review.capture(path, ollama="local")
    assert not path.exists()
    assert len(review.load(path.with_suffix(".partial.json"))) == 13


def test_holdout_does_not_pass_expected_targets_to_capture(review):
    rows = review.holdout_questions()
    assert len(rows) == len({row["id"] for row in rows}) == 14
    assert len({row["scene"] for row in rows}) == 7
    assert all(set(row) == {"id", "scene", "question"} for row in rows)
