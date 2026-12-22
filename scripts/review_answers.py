"""生成离线双人盲审页并合并标注。capture 支持显式选择本机或云端模型。"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = ROOT / "configs" / "answer_review_questions.json"
SOURCE_FIELDS = ("title", "article", "text", "effective_status", "effective_detail")
DIMENSIONS = ("support", "version", "conditions")
CHOICES = {
    "response": ["answer", "appropriate_refusal", "unnecessary_refusal", "unclear"],
    "claim": ["covered", "missing", "neutral", "unclear"],
    **{field: ["yes", "no", "unclear"] for field in DIMENSIONS},
}


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as out:
        out.write(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2))


def required(obj, key):
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"缺少文本字段 {key}")
    return value.strip()


def packet(samples: list[dict]) -> dict:
    """只展示审核需要的字段。题目编号、模型、场景和路由留在本地。"""
    if not isinstance(samples, list) or not samples:
        raise ValueError("样本必须是非空数组")
    seen, cases = set(), []
    for item in samples:
        sample_id = required(item, "id")
        if sample_id in seen:
            raise ValueError(f"重复样本 {sample_id}")
        seen.add(sample_id)
        required(item, "scene")
        answer = required(item, "answer")
        sources = []
        if not isinstance(item.get("sources"), list):
            raise ValueError(f"{sample_id} 缺少 sources 数组")
        for src in item["sources"]:
            required(src, "title")
            required(src, "text")
            sources.append({k: str(src.get(k) or "") for k in SOURCE_FIELDS})
        sentences = []
        for line in re.findall(r"[^。！？；\n]+[。！？；]*", answer):
            if not line.strip():
                continue
            refs = [int(n) for n in re.findall(r"\[(\d+)\]", line)]
            sentences.append({"text": line.strip(), "refs": refs})
        if not sentences:
            raise ValueError(f"{sample_id} 没有可核对的回答")
        cases.append({"question": required(item, "question"), "sentences": sentences, "sources": sources})
    raw = json.dumps(samples, sort_keys=True, ensure_ascii=False).encode()
    return {"batch": hashlib.sha256(raw).hexdigest(), "cases": cases, "choices": CHOICES}


def render(batch):
    template = Path(__file__).with_name("answer_review.html").read_text(encoding="utf-8")
    payload = json.dumps(batch, ensure_ascii=False).replace("<", r"\u003c")
    return template.replace("__REVIEW_DATA__", payload)


def fields(case, index):
    key = f"q{index}"
    yield key, "response"
    yield f"{key}.note", "note"
    for j, sentence in enumerate(case["sentences"]):
        prefix = f"{key}.s{j}"
        yield prefix, "claim"
        for k, _ in enumerate(sentence["refs"]):
            for field in DIMENSIONS:
                yield f"{prefix}.r{k}.{field}", field


def validate(batch, review):
    reviewer = required(review, "reviewer")
    if review.get("batch") != batch["batch"]:
        raise ValueError("审核文件对应的原始样本不同")
    marks = review.get("marks")
    schema = dict(pair for i, case in enumerate(batch["cases"]) for pair in fields(case, i))
    if not isinstance(marks, dict) or marks.keys() != schema.keys():
        raise ValueError("标注字段不完整或多余")
    for key, field in schema.items():
        value = required(marks, key)
        if field != "note" and marks[key] not in CHOICES[field]:
            raise ValueError(f"无效选项 {key}")
        if field == "claim" and value == "covered" and f"{key}.r0.support" not in schema:
            raise ValueError("没有引用的句子不能标注为依据完整")
    return reviewer.casefold()


def summarize(counts):
    def rate(num, den):
        return round(counts[num] / counts[den], 4) if counts[den] else None

    keys = ("samples", "sentences", "citations", "correct", "invalid_numbers", "missing",
            "refusals", "appropriate", "unresolved", "disagreements")
    return {
        **{k: counts[k] for k in keys},
        "confirmed_citation_rate": rate("correct", "citations"),
        "appropriate_refusal_rate": rate("appropriate", "refusals"),
    }


def score(samples, first, second):
    batch = packet(samples)
    if validate(batch, first) == validate(batch, second):
        raise ValueError("需要两位不同的审核者")
    a, b = first["marks"], second["marks"]
    scenes = defaultdict(Counter)
    total = Counter()
    follow_up = []
    for i, (sample, case) in enumerate(zip(samples, batch["cases"])):
        c = Counter(samples=1)
        problems = []

        def consensus(key):
            if a[key] == b[key] and a[key] != "unclear":
                return a[key]
            c["disagreements"] += int(a[key] != b[key])
            c["unresolved"] += 1
            problems.append({"field": key, "labels": [a[key], b[key]]})
            return None

        response = consensus(f"q{i}")
        if response in ("appropriate_refusal", "unnecessary_refusal"):
            c["refusals"] += 1
            c["appropriate"] += int(response == "appropriate_refusal")
            if response == "unnecessary_refusal":
                problems.append({"field": f"q{i}", "issue": response})
        for j, line in enumerate(case["sentences"]):
            c["sentences"] += 1
            key = f"q{i}.s{j}"
            if consensus(key) == "missing":
                c["missing"] += 1
                problems.append({"field": key, "issue": "missing"})
            for k, n in enumerate(line["refs"]):
                c["citations"] += 1
                prefix = f"{key}.r{k}"
                valid = 1 <= n <= len(case["sources"])
                c["invalid_numbers"] += int(not valid)
                labels = {d: consensus(f"{prefix}.{d}") for d in DIMENSIONS}
                if valid and all(v == "yes" for v in labels.values()):
                    c["correct"] += 1
                else:
                    problems.append({"field": prefix, "ref": n, "valid_number": valid, "checks": labels})
        if problems:
            follow_up.append({"id": sample["id"], "issues": problems,
                              "notes": [r[f"q{i}.note"] for r in (a, b)]})
        scenes[sample["scene"]].update(c)
        total.update(c)
    return {"batch": batch["batch"], "overall": summarize(total),
            "by_scene": {s: summarize(c) for s, c in scenes.items()}, "follow_up": follow_up}


def local_generator(model):
    """仅允许已安装的本地模型。禁用环境代理，不转发业务密钥。"""
    import httpx

    url = "http://127.0.0.1:11434/api"
    try:
        installed = httpx.get(f"{url}/tags", trust_env=False).raise_for_status().json().get("models", [])
    except httpx.HTTPError as exc:
        raise ValueError("本机 Ollama 未响应，请确认服务已启动") from exc
    if not any(m.get("name") == model and not m.get("remote_model") and not m.get("remote_host")
               for m in installed) or "cloud" in model.lower():
        raise ValueError("请提供已下载至本机的 Ollama 模型完整名称")

    from app.services.article_selection import SELECTION_PROMPT, ArticleSelection
    from app.services.evidence_plan import EvidencePlan

    def generate(messages, temperature, max_tokens):
        # 采集仅有系统指令与本轮模拟题，不拼入用户历史。限制模型只生成计划对象。
        prompt = "\n".join(m["content"] for m in messages) + "\n只输出一个完整的 JSON 对象。\n回答：\n"
        schema = ArticleSelection if messages and messages[0]["content"] == SELECTION_PROMPT else EvidencePlan
        response = httpx.post(f"{url}/generate", trust_env=False, timeout=180, json={
            "model": model, "stream": False, "think": False, "keep_alive": "2m",
            "prompt": prompt, "raw": True, "format": schema.model_json_schema(),
            "options": {"temperature": temperature, "seed": 42, "num_predict": max_tokens, "num_ctx": 6144},
        }).raise_for_status().json()
        if response.get("done_reason") == "length":
            raise ValueError("本地模型输出被截断，请检查生成长度")
        content = required(response, "response")
        if "<think>" in content or "</think>" in content:
            raise ValueError("本地模型未分离最终回答")
        return content

    return generate


def holdout_questions(independent=False):
    name = "article_independent.json" if independent else "article_holdout.json"
    bank = load(QUESTIONS.with_name(name))
    return [{"id": row["id"], "scene": row["id"].split("-")[1], "question": row["question"]}
            for row in bank]


def capture(path, *, ollama=None, controls=False, common=False, public=False, holdout=False, independent=False):
    """运行独立评测题，不读取用户记录或已有索引，不向模型提供其他目录的材料。"""
    import httpx
    sys.path.insert(0, str(ROOT / "backend"))
    from app.core.config import settings
    from app.repositories.vector_store import reset_store
    from app.services import rag, lexical_kb
    from app.services.ingest import ingest_documents

    if not ollama and not settings.deepseek_api_key:
        raise ValueError("未配置后端模型密钥")
    if sum((common, controls, holdout, independent)) > 1:
        raise ValueError("每次只能选择一组题")
    if holdout or independent:
        if not public or not ollama:
            raise ValueError("独立模拟题仅用于本机公开选编复测")
        questions = holdout_questions(independent)
    elif common:
        bank = load(QUESTIONS.with_name("eval_set_7scenes.json"))["items"]
        questions = [{key: row[key] for key in ("id", "scene", "question")} for row in bank]
    else:
        questions = load(QUESTIONS.with_name("answer_review_controls.json") if controls else QUESTIONS)
    options = {"generate": local_generator(ollama)} if ollama else {}
    rows = []
    with TemporaryDirectory(prefix="answer-review-") as temp:
        settings.kb_source_dir = ROOT / "data" / "kb" / "eval_core"
        if public:
            if not ollama:
                raise ValueError("公开选编复测只使用本机模型")
            from public_laws import CATALOG, DEFAULT, check, relative_path
            extended = DEFAULT.with_name("public_laws_v3")
            directory = extended if extended.is_dir() else DEFAULT
            entries = [item for item in load(CATALOG) if not item.get("optional")
                       or (directory / relative_path(item)).exists()]
            check(directory, entries)
            settings.kb_source_dir = directory
        settings.vector_store_dir = Path(temp)
        settings.rerank_mode = "heuristic"
        settings.critic_enabled = False
        reset_store()
        lexical_kb.load_docs(force=True)
        stats = ingest_documents(settings.kb_source_dir)
        if stats["parsed_fail"] or not stats["chunks_added"]:
            raise ValueError("演示语料入库失败，请先检查本地嵌入模型")
        failures = []
        for item in questions:
            try:
                result = rag.answer_slow(item["question"], **options)
            except (ValueError, httpx.HTTPError) as exc:
                if not ollama:
                    raise
                failures.append(item["id"])
                print(item["id"], str(exc), flush=True)
                continue
            print(item["id"], result.routed_reason, len(result.sources), flush=True)
            rows.append({**item, "answer": result.answer, "sources": result.sources,
                         "corpus": "public_laws" if public else "eval_core",
                         "model": ollama or settings.deepseek_chat_model, "route": result.routed_reason,
                         "issues": result.critic_issues})
    if failures:
        partial = path.with_suffix(".partial.json")
        save(partial, rows)
        raise ValueError(f"生成失败 {failures}，已单独保存有效样本 {partial}")
    save(path, rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    live = commands.add_parser("capture")
    mode = live.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true", help="发送独立模拟题和演示摘录，产生模型费用")
    mode.add_argument("--ollama", metavar="MODEL", help="用本机已有模型生成，不使用云端密钥")
    group = live.add_mutually_exclusive_group()
    live.add_argument("--public", action="store_true", help="使用已校验的公开选编，仅供本机模型复测")
    group.add_argument("--controls", action="store_true", help="单独运行明确指向演示摘录的三道对照题")
    group.add_argument("--common", action="store_true", help="用 35 道检索题单独检查生成效果，不向模型提供期望法名")
    group.add_argument("--holdout", action="store_true", help="独立模拟题，需配合 --public 和 --ollama")
    group.add_argument("--independent", action="store_true", help="P6 新模拟题，需配合 --public 和 --ollama")
    prepare = commands.add_parser("prepare")
    merge = commands.add_parser("score")
    merge.add_argument("--reviews", type=Path, nargs=2, required=True)
    for command in (live, prepare, merge):
        command.add_argument("--out", type=Path, required=True)
        if command is not live:
            command.add_argument("--input", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.out.exists():
            raise ValueError("输出文件已存在，请指定新路径")
        if args.command == "capture":
            capture(args.out, ollama=args.ollama, controls=args.controls, common=args.common,
                    public=args.public, holdout=args.holdout, independent=args.independent)
        elif args.command == "prepare":
            save(args.out, render(packet(load(args.input))))
        else:
            report = score(load(args.input), *map(load, args.reviews))
            save(args.out, report)
            print(json.dumps(report["overall"], ensure_ascii=False))
        print(args.out)
    except (ValueError, OSError, AttributeError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
