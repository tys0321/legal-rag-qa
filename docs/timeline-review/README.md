# 第四轮产品验收 · 首页、回答依据与案件时间线

从[咨询首页](home4.png)发起问题，按需补充事实，点回答中的编号核对来源。保存个人案件后，可按日期查看案情、材料和待办。[手机端首页](home4-m.png)

## 三条验收路径

1. **开始咨询**。点常见问题会填入输入框，修改后再发送。在首页也可以进入「我的案件」「按问题选择类别」「找律师」。试用“我网购假货花了2600元，想退款。”，[查看仅追问凭证的效果](follow4.png)。消费、交通和行政场景会先尝试从用户描述中提取已知信息，仍支持跳过补充。
2. **核对依据**。打开[回答引用](cites4.png)和[案件分析报告](report4.png)，点编号展开对应原文。示例中模型先引用第 3 条检索结果，再引用第 1 条，页面按引用顺序重编为 1 和 2。收起后再次点击相同编号仍可定位。[手机端报告](report4-m.png)
3. **复盘案情**。在「我的案件」打开已保存的档案，选择[案件时间线](time4.png)。点「核对原文」查看日期的上下文。可添加、编辑、删除手动事件，在[待办](tasks4.png)中新增任务、安排日期、勾选完成，返回案件后清单同步更新。[手机端时间线](time4-m.png)

## 时间线的数据范围

- 浏览器读取当前案件的摘要、已保存的材料摘录、手动事件和待办。按完整日期升序排列，同一天保留不同来源。缺少年份、相对时间和无效日期不推算，原文可展开核对。自动提取的日期只表示文字中提到的日期。
- 摘录按确认文本重新整理，删除后下次打开时间线不再显示。报告的例示日期、文件上传时间、助手建议不作为案情日期。个人计划日期独立于律师案件的期限，不推算法定期限。
- 打开时间线不会请求云模型。手动事件与计划日期复用个人案件的元数据字段，编辑不改写材料和报告，也不会自动加入律师咨询或模型请求。

## 验收结果与限制

| 项目 | 结果 |
| --- | --- |
| 生产构建 | TypeScript 类型检查和 Vite 构建通过 |
| 离线测试 | 后端 17 个文件共 297 项通过，Starlette 测试客户端有 1 条依赖弃用警告。前端时间线 5 项通过 |
| 浏览器 | Edge 在 1366 × 820 和 390 × 844 视口验证桌面与手机页面，并用 360 × 740 检查待办编辑。复测材料识别、授权、发布、撤回、认领、重复转档与律师工作台 |
| 验收环境 | 本地 FastAPI 和生产构建，内存数据库、模拟账号、示例检索结果和模型回复。中文工资记录图片使用本地 OCR 识别。未连接真实 MySQL、线上法库或云模型 |

检索问答与报告排除明确标记为已失效、已废止或尚未生效等来源。效力提示根据本地数据生成。无法确认的来源标注「效力待核实」。校验会核对法名、条号和引用编号，区分“第十条”和“第十条之一”。旧索引如果同时缺失附加条号和正文开头，无法可靠还原。本次未重建用户索引。条款语义、复杂跨条引用与具体适用性仍需人工复核。截图中的示范法和模型内容均为测试数据。

在项目根目录使用本机虚拟环境、Node.js 24 与已安装的前端依赖复测。

```powershell
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider backend/tests/test_personal_case_acceptance.py backend/tests/test_personal_matter.py backend/tests/test_product_acceptance.py backend/tests/test_smart_guidance.py backend/tests/test_rag.py backend/tests/test_m1_rag.py backend/tests/test_m2_risk_slots.py backend/tests/test_router.py backend/tests/test_article_match.py backend/tests/test_lexical_kb.py backend/tests/test_material_analysis_acceptance.py backend/tests/test_personal_services.py backend/tests/test_lead_privacy.py backend/tests/test_personal_timeline.py backend/tests/test_answer_quality.py backend/tests/test_answer_quality_acceptance.py backend/tests/test_phase2.py -q
node --test frontend/tests/timeline.test.mjs
npm.cmd --prefix frontend run build
```
