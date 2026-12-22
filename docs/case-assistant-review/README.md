# 第五轮产品验收 · 我的案件、案件助手与文书版本

## 体验路径

1. 普通用户打开[我的案件](overview5.png)，查看进行中的案件总数、待办数、已过计划日的事项和材料准备进度。近期待办包含已过计划日、今天及未来 7 天的安排，按北京时间计算。可切换到全部待办，点击任务进入对应案件，勾选后可以撤销。下方支持按标题、类别、摘要搜索，或按案件状态筛选。[手机端概览](overview5-m.png)
2. 进入进行中的案件，查看[案件助手](today5.png)。助手按你设置的日期、尚未勾选的材料和摘录给出下一步建议，支持标记和撤销。时间线里可以调整日期。上传摘录不会自动把同名清单项标为备齐。关闭案件后停止显示行动建议，概览不再计入该案。[手机端案件助手](today5-m.png)
3. 已有初步分析报告时，展开[AI 报告建议](assistant5.png)，可查看对应报告，或选择「整理为待办」。核对建议并编辑成一条 200 字以内的任务，可选计划日期，点击「保存待办」后才写入清单。相同名称的未完成事项会提示重复。
4. 从「案件工具」打开劳动人事争议仲裁申请书、消费投诉书或民事起诉状。[核对表单](form5.png)里的案情、诉求和已勾选材料的名称，补全必填项后生成。编辑正文并[预览修改](edit5.png)，导出 Word 或 PDF。[手机端预览](edit5-m.png)
5. 用「保存为新版本」将当前正文存到本案。返回同一案件的同一模板，可[打开、另存或删除版本](versions5.png)。下载不会保存修改，删除文书版本不会删除个人文书历史。

## 数据和功能范围

- 概览根据本人的案件清单统计进度。计划日期由用户设置，系统不推算法定期限。案件助手读取本案信息并按规则排序，单独展示最近一份符合结构要求的系统初步分析里的待核实事项与建议。打开助手不会触发云端分析。报告可能早于最新的案情变化，采纳前应再次核对。
- 生成文书沿用本地模板。先前的个人文书历史会保存生成时的表单与原稿，本案版本单独保存修改后的正文和模板编号。不会自动加入文件原文、发布律师咨询或提交文书。仍有「待填写」时允许导出带提醒的草稿。
- 对于历史报告，按个人案件归属、写入路径、标题、来源和内容结构筛选。历史数据没有独立的来源签名。清单快捷操作先重读记录防止误选，多个页面同一时间保存仍可能有并发冲突。

## 验收结果

| 项目 | 结果 |
| --- | --- |
| 前端与后端 | 前端类型检查与生产构建通过。9 项前端规则测试、331 项后端离线测试通过，测试客户端有 1 条依赖弃用警告 |
| 浏览器 | Edge 的 1366 × 820 和 390 × 844 视口。两份虚构案件验证跨案件汇总、搜索、完成与撤销、关闭过滤、建议转待办、报告定位以及文书版本切换 |
| 文件内容 | 三种文书通过 Word 回读。浏览器实测劳动仲裁申请书两次修改，下载 Word 和 PDF 后核对第二版内容、草稿提示及标题，重新进入后可分别打开两个版本 |
| 排版 | PDF 已逐页检查。系统缺少 LibreOffice，原生 Word 自动导出预览超时，改用备用渲染器预览 DOCX，部分中文段落换行可能与 Word 有差异。实际部署的 PDF 导出环境需要可用的中文字体 |
| 回归 | 材料 OCR、授权分析、时间线、发布与撤回、待审核律师匿名概览、律师认领和转档通过浏览器复测 |

浏览器验收使用本地 FastAPI、生产构建、内存数据库和模拟登录、检索、模型回复。未连接真实 MySQL 或外部模型，未评估法律结论或文书适用性。截图均为演示数据。

在项目根目录运行离线验证。

```powershell
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider backend/tests/test_personal_case_acceptance.py backend/tests/test_personal_matter.py backend/tests/test_product_acceptance.py backend/tests/test_smart_guidance.py backend/tests/test_rag.py backend/tests/test_m1_rag.py backend/tests/test_m2_risk_slots.py backend/tests/test_router.py backend/tests/test_article_match.py backend/tests/test_lexical_kb.py backend/tests/test_material_analysis_acceptance.py backend/tests/test_personal_services.py backend/tests/test_lead_privacy.py backend/tests/test_personal_timeline.py backend/tests/test_answer_quality.py backend/tests/test_answer_quality_acceptance.py backend/tests/test_phase2.py backend/tests/test_case_guidance.py backend/tests/test_guidance_acceptance.py backend/tests/test_export_layout.py -q
node --test frontend/tests/caseOverview.test.mjs frontend/tests/timeline.test.mjs
npm.cmd --prefix frontend run build
```
