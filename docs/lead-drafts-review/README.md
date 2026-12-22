# 第六轮产品验收 · 律师咨询草稿箱

## 体验路径

1. 从「找律师」输入至少两个字的标题，或在「我的案件」选择一条案件，点「找律师」核对预填内容。点「保存草稿」后可离开。没有自动保存，未保存的修改在切换页面时会提示。
2. 在「我的律师咨询」点[草稿](list6.png)，按卡片提示补充缺失项。选择一条记录[继续编辑](edit6.png)，可再次保存，或点「删除草稿」并确认。删除私人案件不会同时删除咨询草稿。[手机端列表](list6-m.png)和[手机端编辑](edit6-m.png)使用虚构数据。
3. 发布前填写联系方式，确认展示范围。修改内容或可选授权后需要再次确认。成功发布的咨询沿用草稿编号，进入待认领状态，认领前可撤回。

## 保存范围与接口

草稿保存在服务端，不进入律师广场。只有本人能编辑、删除和发布，管理账号保留查看权限。保存时仅发送标题、类别、地区和摘要，保存成功会清空联系方式和授权选项。自由文本里的隐私仍需自行核对，尤其是姓名、地址和联系方式。

| 操作 | 接口 | 约束 |
| --- | --- | --- |
| 新建 | `POST /api/leads/drafts` | 标题必填，其他三项可省略 |
| 修改 | `PUT /api/leads/{id}/draft` | 整份替换，缺省字段置空 |
| 发布 | `POST /api/leads/{id}/publish` | 提交完整表单和布尔值 `publish: true` |
| 删除 | `DELETE /api/leads/{id}/draft` | 通过现有外键级联删除咨询事件，保留操作审计 |

旧版 `POST /api/leads` 可直接发布，省略发布确认时保存草稿并丢弃联系方式和授权。通用状态接口不再接受涉及草稿的状态变更。发布和删除会核对当前状态，多个页面编辑同一份未发布草稿时以后一次保存为准。发布状态与内容在同一条 SQL 中更新，事件和审计独立写入。

## 验收结果

- 368 项后端离线测试通过，含 37 项草稿测试。有一条 Starlette 测试客户端依赖弃用警告。12 项前端测试、类型检查和生产构建通过。
- Edge 浏览器在 1366 × 915 和 390 × 844 两种视口验收。覆盖仅标题保存、案件预填、离开提醒、重复保存、发布授权重置、原编号发布、撤回、删除取消与确认。模拟表单校验失败后输入仍保留，直接发布路径正常。
- 使用本机 FastAPI、内存 SQLite 和模拟账号，未连接真实 MySQL、律师或外部模型。复测可在项目根目录执行以下命令。

```powershell
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider backend/tests/test_lead_drafts.py backend/tests/test_personal_case_acceptance.py backend/tests/test_personal_matter.py backend/tests/test_product_acceptance.py backend/tests/test_smart_guidance.py backend/tests/test_rag.py backend/tests/test_m1_rag.py backend/tests/test_m2_risk_slots.py backend/tests/test_router.py backend/tests/test_article_match.py backend/tests/test_lexical_kb.py backend/tests/test_material_analysis_acceptance.py backend/tests/test_personal_services.py backend/tests/test_lead_privacy.py backend/tests/test_personal_timeline.py backend/tests/test_answer_quality.py backend/tests/test_answer_quality_acceptance.py backend/tests/test_phase2.py backend/tests/test_case_guidance.py backend/tests/test_guidance_acceptance.py backend/tests/test_export_layout.py -q
node --test frontend/tests/*.test.mjs
npm.cmd --prefix frontend run build
```
