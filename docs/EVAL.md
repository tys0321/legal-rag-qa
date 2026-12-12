# 评测说明（EVAL）

本项目有两套评测，**测的不是同一件事**。混着看会得出错误结论。

| | ① 覆盖度评测 | ② 检索质量评测 |
|---|---|---|
| 脚本 | `scripts/run_eval_citations.py` | `scripts/run_eval_retrieval.py` |
| 回答的问题 | 知识库里**有没有**这部法 | 正确的条文**能不能排进 Top-K** |
| 依赖 | 纯词面，不需要向量库/模型 | 完整 `hybrid_search` 链路 |
| 语料 | `data/kb/eval_core`（16 部种子集） | 全量索引（377 部 / 26,371 切片） |
| 指标 | 法规命中率 | 法规命中 + **条级命中** + MRR |

一句话：**① 测覆盖度，② 测排序质量。①的 100% 不能当作 ② 的成绩。**

## 用例集

`configs/eval_set_7scenes.json`，7 个场景 × 5 题 = 35 题：

劳动用工、房屋租赁、婚姻家事、交通事故、消费维权、行政诉讼、合同纠纷。

每条用例字段：

```json
{
  "id": "labor-02",
  "scene": "劳动用工",
  "question": "未签劳动合同工作满一年，能否主张二倍工资？",
  "expected_laws": ["劳动合同法"],
  "expected_articles": ["第八十二条"]
}
```

- `expected_laws`：命中标题包含任一关键词即算命中（子串匹配）。
- `expected_articles`：条级期望。**只在问题存在唯一主条文时填写**；无唯一条文、或该法规不在索引里，留空数组，不计入条级分母。

## 跑法

```powershell
$env:PYTHONPATH = "backend"

# ① 覆盖度
.\.venv\Scripts\python.exe -X utf8 scripts/run_eval_citations.py

# ② 检索质量（生产默认 top_k=4）
.\.venv\Scripts\python.exe -X utf8 scripts/run_eval_retrieval.py --top-k 4
```

② 会同时输出 Markdown 表格和 `data/logs/eval_retrieval_report.json`，未命中的题会逐条列出「期望条文 / 实际 Top-1」，方便归类失败模式。

## 怎么读结果

- **法规命中高、条级命中低** → 排序问题，不是知识库问题。优先做精排，不要急着扩数据。
- **两者都低** → 先看知识库缺口（法规根本不在库里），再看切块粒度。
- **某场景集体偏低** → 大概率是该场景的法条被并入了章级块，或该领域的同义表达没被覆盖。

## 一个必须注意的坑

在**没有配置嵌入模型**的机器上跑 ②，链路会自动降级为词面兜底（`lexical_kb`），此时：

- 稠密通道不工作 → 语义召回缺失；
- BM25 对自然语言查询可能返回空（得分被非正过滤）→ 只剩条款精确匹配和词面兜底。

本机实测这种状态下条级命中只有 **46.9%**。**这个数字不是产品质量，是环境没配好。**

采信数字前请确认：

1. `data/models` 下有当前 `EMBEDDING_MODEL` 对应的模型缓存（新版 fastembed 用 `models--<repo>` 目录结构，旧版是 `fast-<name>`，命名不一致会导致 `is_embedder_ready()` 返回 False）；
2. `RETRIEVE_TOP_K` / `HYBRID_CANDIDATE_K` 是你要评估的那组值；
3. 向量库已入库（`store.load()` 后 `_vectors` 非空）。

## 下一步要补的评测

1. **引用忠实度**：答案里每个 `[n]` 是否真的支持那句话（现在只校验"映射得到"，不校验"语义支持"）。
2. **真实提问分布**：用线上日志替换构造题。
3. **边界用例**：模糊问题、多法条交叉、新旧法冲突。
