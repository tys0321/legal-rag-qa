# 第七轮产品验收 · 案件追问与更新分析

## 沿用已有案件

1. 在「我的案件」打开进行中的案件，点[回答追问](assistant7.png)。也可直接进入「分析报告」。原对话仍可独立打开。
2. [核对问题来源](question7.png)，回答后保存。可以换一题，或通过「补充新进展」多次记录变化和更正。未保存的回答在换题时会提示。[手机端回答](question7-m.png)和[材料核对](material7-m.png)展示了两个不同来源。
3. 选择「将这条回答加入分析」，或从本案记录中勾选问答、手工时间线事件和材料摘录。默认只带入已保存的摘要和诉求。核对[本次发送全文](preview7.png)，按需遮盖或编辑，确认本次授权。
4. 生成[新报告](report7.png)后，旧报告仍可回看。点击「继续回答追问」查看下一题。删除问答不会修改已有报告，删除报告也不会删除已保存的问答。删除整个私人案件将同时删除其问答。

## 追问与数据边界

- 打开追问、保存回答均不调用云模型。系统优先采用本案最近一份符合结构要求的初步分析中的追问，最多三条。旧报告可根据待核实事项提出问题。未勾选材料及按案件类型提出的事实问题由本地规则整理。未勾选只表示待核对，回答不修改清单或案情。
- 已答问题按原文去重，措辞不同的相似问题可能再次出现。常见个人号码、索取联系方式和链接的过滤依赖规则，发送前仍应核对。历史报告与提问可能包含过时信息。未选历史记录不会由分析接口自动补充。
- `GET /api/matters/{id}/follow-up` 返回当前问题和报告编号。`POST` 同路径只接受 `key` 和 `answer`，回答去空后限 1 至 1500 字。系统重新核对问题和案件归属，按独立的 `followup` 记录保存在现有附件表，无数据库迁移。问题已过期或案件已关闭时返回 409。多个服务进程同时回答同题仍可能产生重复记录。

## 验收记录

- 400 项后端离线测试通过，含 32 项追问测试。Starlette 测试客户端产生一条依赖弃用警告。15 项前端测试、类型检查和生产构建通过。
- Edge 使用 1366 × 915 和 390 × 844 视口。保存两条回答，勾选其中一条和一项手工事件，修改预览后核对实际请求。未选的回答、摘录没有进入请求。已验证换题取消、修改后重新授权、报告历史保留、新追问刷新、删除问答清除选择和授权。
- 使用虚构数据、本地 FastAPI、内存 SQLite、模拟登录、检索和模型回复。未实测 MySQL、多进程并发或真实模型生成内容的准确性。

在项目根目录执行离线回归。

```powershell
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider backend/tests/test_case_follow_up.py backend/tests/test_lead_drafts.py backend/tests/test_personal_case_acceptance.py backend/tests/test_personal_matter.py backend/tests/test_product_acceptance.py backend/tests/test_smart_guidance.py backend/tests/test_rag.py backend/tests/test_m1_rag.py backend/tests/test_m2_risk_slots.py backend/tests/test_router.py backend/tests/test_article_match.py backend/tests/test_lexical_kb.py backend/tests/test_material_analysis_acceptance.py backend/tests/test_personal_services.py backend/tests/test_lead_privacy.py backend/tests/test_personal_timeline.py backend/tests/test_answer_quality.py backend/tests/test_answer_quality_acceptance.py backend/tests/test_phase2.py backend/tests/test_case_guidance.py backend/tests/test_guidance_acceptance.py backend/tests/test_export_layout.py -q
node --test frontend/tests/*.test.mjs
npm.cmd --prefix frontend run build
```
