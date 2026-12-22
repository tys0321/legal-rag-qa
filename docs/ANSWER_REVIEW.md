# 法律回答独立复核

这个流程测量回答里每次出现的引用。原有 [35 道检索题](../configs/eval_set_7scenes.json) 只统计候选标题。本流程使用[另外 14 道问题](../configs/answer_review_questions.json)，每个场景两题，覆盖事实不足、版本、例外条件与无对应依据的请求。这组题已用于调试拒答和引用规则，正式验收请另留未参与调试的样本。

## 先打开演示页

在仓库根目录使用项目 Python。下列命令只处理三份虚构样本，生成的单文件 HTML 可离线打开。已有输出不会被覆盖，重跑时请换文件名。

```powershell
python scripts/review_answers.py prepare --input configs/answer_review_demo.json --out data/logs/demo-review.html
```

演示样本故意包含无引用的结论、颜色不一致的引用、版本不明和拒答。用它熟悉页面，演示分数不能用于评估模型。

## 准备待审核回答

本机采集可给 `capture --ollama` 增加 `--public`，使用校验后的[公开法条选编](PUBLIC_LAWS.md)建立临时索引。用 `eval_article_targets.py --answers` 统计采集结果中目标法名和条号的命中情况，逐句适用性仍按下文独立审核。

可直接使用已匿名化的 JSON 数组，格式见 [answer_review_demo.json](../configs/answer_review_demo.json)。每条记录需有唯一 `id`、`scene`、`question`、`answer` 和 `sources`。编号从 1 开始，按最终展示给用户的来源顺序排列。每个来源必须含 `title` 和 `text`，建议保留 `article`、`effective_status` 与 `effective_detail`。无依据回答的资料列表可为空。审核个人报告时可将其 `analysis` 填到 `answer` 中。

也可采集真实模型回答。先按[部署说明](DEPLOY.md)准备本地嵌入模型。两种采集方式均使用全新临时索引，只读取演示目录，启用启发式重排，关闭模型二次自评，逐题调用 `rag.answer_slow`。不覆盖历史会话、事实追问或个人报告生成路径。下列命令任选一种，输出到不同文件。

本机测试需启动 Ollama 并预先下载相应模型，使用本地完整模型名。脚本直连本机回环地址，不传后端密钥。加上 `--controls` 可单独运行[三道具名条文对照题](../configs/answer_review_controls.json)。对照题用于检查明确有相关材料时能否正常回答。`--common` 用 35 道检索题单独采集生成结果，只传问题，不给出期望法名。三组请分开审核。中途出现超时、输出截断或缺少最终回答时，会将成功样本单独写入 `.partial.json` 并返回失败。

```powershell
$env:HF_HUB_OFFLINE = "1"
python scripts/review_answers.py capture --ollama deepseek-r1:8b --out data/logs/answers.json
python scripts/review_answers.py capture --ollama deepseek-r1:8b --controls --out data/logs/controls.json
python scripts/review_answers.py capture --ollama deepseek-r1:8b --common --out data/logs/common.json
```

云端测试需配置后端密钥，确认允许发送模拟题、演示法规片段并产生模型费用后，再执行以下命令。

```powershell
python scripts/review_answers.py capture --live --out data/logs/answers.json
```

## 核对两轮变化

```powershell
python scripts/compare_answer_runs.py --before data/logs/p2-answers.json --after data/logs/p3-answers.json --out data/logs/answer-changes.json
```

对比工具要求同一组题号、问题、场景和模型名称，拒绝未完成的 `.partial.json`。它只输出状态、问题代码、变化题号和变化标记，保留原始批次供人工核对。语料版本、采样设置和生成接口差异需另行记录。带引用仅代表编号有效，不能证明摘录相关、法规有效、覆盖了所问的请求或适用于案情。

结构化问答要求模型逐句选择来源、抄录片段并提出概括。默认只呈现服务器从原材料截取的句子和可选追问。请评估用户实际看到的文字和材料，特别留意原句是否只说了一般规则、缺少其他条文中的例外，或者只在主题上相似。具体边界见[生成链路说明](EVIDENCE.md)。

## 双人独立标注

```powershell
python scripts/review_answers.py prepare --input data/logs/answers.json --out data/logs/review.html
```

两位审核者分别打开同一份生成的 HTML，使用不同代号，各自完成后导出 JSON。页面不展示模型、路由、样本 ID 或另一人的意见。文件包含完整问题、回答与引用片段，请先核对是否已匿名化。可以保存和载入进度，浏览器不会自动把标注写回原文件。

1. **判断回应方式**。区分实质回答、合理拒答或追问、可以回答但拒答、无法确认。无依据时提示补充事实可属于合理追问。
2. **逐句检查缺口**。法律判断缺少出处时选“存在缺少引用的判断”。一句含多个判断时，只要有一项缺失就标记该句，并在备注定位具体判断。事实、核对建议等可单独标注。
3. **逐处核对引用**。检查原文是否支持对应判断、版本在事项发生时是否适用、适用条件及例外是否满足。必要时对照权威发布原文，在备注记下定位、版本日期与疑点。缺少足够信息应选“无法确认”。
4. **保留差异**。将两人的独立文件交给同一负责人合并。代号用于识别重复提交，无法验证身份。合并时必须使用生成审核页时的原始 JSON。

```powershell
python scripts/review_answers.py score --input data/logs/answers.json --reviews data/logs/A.json data/logs/B.json --out data/logs/report.json
```

将示例中的 `A.json` 和 `B.json` 替换成导出文件名。合并会拒绝同代号、不同批次、漏标、多余字段和不合法的选项。

## 查看结果

- `overall` 与 `by_scene` 分别报告全部及分场景的样本、句子、引用和拒答数量。
- `confirmed_citation_rate` 为双人确认正确的引用数除以全部标准 `[n]` 标记出现次数。重复编号逐次计入。编号必须有效，三项检查均需两人一致确认。分歧、未知和越界都保留在分母中。引用为空时结果为 `null`。
- `missing` 统计双人一致认为缺依据的句子数。分句按中文句尾、分号与换行，无法自动拆分同句的多个判断。与引用确认率一起看，防止少引用掩盖遗漏。
- `appropriate_refusal_rate` 仅在双方对拒答类别达成一致的样本中计算。没有一致认定的拒答时为 `null`。
- `unresolved` 统计意见不同或无法确认的字段数，`disagreements` 只统计意见不同的字段。按 `follow_up` 里的样本 ID 和定位复核，`q0.s1.r0` 表示第 1 题、第 2 句、第 1 次引用。保留两份原标注与复核记录。

当前检查只自动识别部分明确的错引与无依据断言。法条的完整性、适用性及回答语义仍需人工核查。
