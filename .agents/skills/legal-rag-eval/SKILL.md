---
name: legal-rag-eval
description: 在 legal-rag-qa 中复核法规检索、混合召回、重排、效力标签或引用验证改动。用于定位命中率异常、识别词面回退并比较同一评测集上的改动前后结果。
---

从含 `backend/pytest.ini`、`configs/eval_set_7scenes.json` 的仓库根目录运行。使用项目 Python。默认用离线启发式重排，在子进程中设置 `RERANK_MODE=heuristic`、`HF_HUB_OFFLINE=1`，避免本机配置触发模型请求。

## 先区分测量对象

- `python scripts/run_eval_citations.py --mode lexical --out data/logs/eval-lexical.json` 只按评测种子集的标题和正文粗排。
- `python scripts/run_eval_citations.py --mode retrieval --top-k 3 --out data/logs/eval-retrieval-3.json` 使用已入库索引，调用 `store.search` 时最低分设为 0。验证每题至少一条向量结果时加 `--require-vector`。该开关只检查前 K 条，K 很小时向量候选可能被其他通道挤出。按需用 1、8 重跑，分别写到不同文件。比较改动时保持语料、重排方式、K 值和问题集一致。避免覆盖需要保留的基线。
- 评测脚本按任一期望法名子串命中计分。检查 `fallback_count`、`vector_hit_queries` 和未命中题目的 `id`、`top_titles`、`matches`。混合通道也可能只返回 BM25 或精确条号。覆盖率只描述当前语料标题。
- 检查引用策略时另跑 `python -B -m pytest backend/tests/test_answer_quality.py backend/tests/test_answer_quality_acceptance.py backend/tests/test_article_match.py backend/tests/test_m1_rag.py -q`。这些测试验证程序规则。要评估真实回答的引用准确率，还需逐条核对生成结论、引用原文、版本与适用条件，单独说明抽样范围与未验证项。

## 具体条文命中

按 `docs/PUBLIC_LAWS.md` 设置成对的来源和索引目录。用 `python scripts/eval_article_targets.py --out data/logs/items.json` 核对法名和条号。另加 `--paraphrases` 并改用新输出文件单测口语题。用 `--answers` 指定采集结果核对实际引用。分开报告语料覆盖、前三命中、回答带引用和引用目标条文四项。

独立模拟题使用 `--holdout`。先按 `docs/ARTICLE_SELECTION.md` 采集本地回答，再核对条号。模型输入中排除目标和评分字段。调试过的题须标记为开发题，另留新题单独验收。

P6 新题使用 `--independent`，`--holdout` 对应的上一批题已参与 P6 开发。见 `docs/CONSULTATION.md`。分别核对阅读提示与原文引用，按最终卡片顺序验证编号。多轮测试另查更正后的事实、跨话题隔离和追问是否重复。

## 容量测试

用 `python scripts/benchmark_search.py --baseline docs/benchmarks/search-before.json --out data/logs/search-check.json` 对比检索返回顺序、片段编号、通道和分数。合成语料只用于测性能。指标和限制见 `docs/PERFORMANCE.md`。

## 回答审核

按 `docs/ANSWER_REVIEW.md` 区分虚构样本、独立模拟题和真实生成。离线跑 `python -B -m pytest backend/tests/test_answer_review.py backend/tests/test_answer_quality_acceptance.py -q`。用 `scripts/review_answers.py prepare` 制作不显示模型信息的复核页，用 `score` 合并两份独立标注。单列确认引用数、总引用次数、缺依据句数、合理拒答及分歧。不得用自动填写结果代替人工评审。只有明确需要真实模型评测并允许发送模拟题与演示摘录时才执行 `capture --live`。

本机可用已下载的 Ollama 模型运行 `capture --ollama 模型名`。另加 `--controls` 单独跑三道具名条文题，分别统计带引用返回、校验拦截、依据不足和未命中。`--common` 只用 35 道检索题另测生成。用 `scripts/compare_answer_runs.py --before 旧批次 --after 新批次 --out 新报告` 核对逐题变化。测试 `backend/tests/test_evidence*.py` 覆盖原文定位、条件保留、复核改写和引用重排。调试用题与验收留出题分开。

## 定位问题

索引为空时保留失败信息，单列词面基线。出现回退时先检查 `services/embeddings.py` 对当前快照的判断，再检查实际向量生成和 `services/hybrid_retrieve.py` 的各通道。Windows 上存在大文件也可能无法读取 Linux 建立的快照链接。诊断使用模拟问题，不通过重建用户索引来消除评测异常。
