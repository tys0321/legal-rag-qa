# Legal RAG QA · 法律知识问答助手

面向普通用户和法律从业者，支持整理案件材料、检索法规、查看回答引用与继续追问。遇到材料不足、法规效力待核实或无法核对引用时，界面和回答应保留相应提示。演示语料仅用于开发和评测。

[部署与联调](docs/DEPLOY.md) · [架构判断与改造顺序](docs/ARCHITECTURE.md) · [协作约定](AGENTS.md) · [检索评测](.agents/skills/legal-rag-eval/SKILL.md)

## 当前实现

```text
React 18 + TypeScript + Vite
    └─ /api → FastAPI
              ├─ 账号、会话、案件、律师与管理权限 → MySQL 8
              ├─ 法规检索 → 条号匹配 + BM25 + 本地 BGE 向量 → 融合与重排
              └─ 法律问答 → 检索摘录 → DeepSeek → 引用校验 → 回答或提示补充事实
```

- 个人工作台按案件组织材料、分析和后续操作。律师与管理员使用独立工作区，接口权限由后端校验。
- 本地索引存储在 `vectors.npy` 与 `meta.jsonl`。缺少向量模型时仍可使用已有索引的稀疏检索和文本兜底。Compose 默认启动 Web、API 和 MySQL。
- 问答按问题类型分流。法律问题走检索与引用校验，常规寒暄可以走快速回复。真实生成需要配置后端模型服务。

## 快速开始

从本仓库根目录执行，以下使用 PowerShell、Python 3.11、Node.js 24 和 pnpm 9.15.0。已有环境可以直接执行最后一行。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
pnpm --dir frontend install --frozen-lockfile --ignore-workspace
.\.venv\Scripts\python.exe scripts/check.py
```

该检查覆盖离线后端、前端测试、类型检查和生产构建。启动应用需要 MySQL，配置与启动方式见[部署说明](docs/DEPLOY.md)。数据库写入测试单独运行。

## 评测与历史数据

[P7 咨询结果页](docs/consultation-review/RESULTS.md)包含手机与电脑截图、材料清单、接口兼容性和浏览器验收范围。

[P6 多轮咨询与阅读提示](docs/CONSULTATION.md)记录一次六轮咨询、补充与更正处理方式，以及另外 80 道单轮问题的实测结果。

[P5 选条、追问与口语检索](docs/ARTICLE_SELECTION.md)记录了 66 道模拟问题的本机生成结果、独立题排名和复现命令。

[公开法条选编与实测](docs/PUBLIC_LAWS.md)包含独立建库、检索和逐题排名。全库入口及 40 份法规、885 条选编的复核结果见[全库核验和问答测试](docs/LIBRARY_REVIEW.md)。默认服务仍使用自己的配置。

[逐句引用与本地模型实测](docs/EVIDENCE.md) 说明咨询何时展示原文、何时需补充材料，以及如何检查错引和拒答。

[本地性能与回答质量复测](docs/PERFORMANCE.md) 包含 26,371 个模拟片段的并发基线、入库对比、本机模型诊断及复现命令。

[法律回答独立复核](docs/ANSWER_REVIEW.md) 提供 14 道独立问题、离线审核页和双人标注合并工具。可先用 3 份虚构样本演练，无需模型密钥。

仓库附带 16 份演示文本和 7 个场景的 35 道题。法名命中衡量检索结果，回答引用准确率还需要核对结论、原文、效力与适用条件。复现步骤和指标限制见[架构说明](docs/ARCHITECTURE.md)。

可运行 `python scripts/run_eval_retrieval.py` 检查法名和已标注条号的排名。早期检索结果与修复过程见[检索评测记录](docs/EVAL.md)和[评测复盘](docs/复盘-100%25的陷阱.md)。

早期 MVP 记录为 377 部法规、26,371 个切片、28 名注册用户和 146 条对话，开发周期约两个月。以上为历史记录。仓库未包含全量知识库或用户数据。

## 项目职责与历史界面

作者独立完成需求分析、法规采集、产品设计、检索问答、前后端开发和测试。早期原型使用 Streamlit 和 Dify，当前代码入口为 `frontend/src/App.tsx` 和 `backend/app/main.py`。

历史截图包括[主界面](screenshots/01-home.png)、[引用溯源](screenshots/02-chat.png)、[管理后台](screenshots/03-admin.png)、[快照管理](screenshots/04-version.png)和[高保真原型](screenshots/05-prototype.png)。

## License

MIT License
