# 第三轮产品验收 · 从个人材料到律师办案

普通用户从「我的案件」打开一份已保存的案件。材料存档、云端分析、发布律师咨询各自需要确认。示例使用虚构的欠薪争议，报告中的法律名称和文字均为演示数据。

## 体验流程

1. 在「材料摘录」选择文件。[核对图片识别结果](read.png)，将识别错误的金额改正后确认保存。系统根据确认稿重新识别日期和金额。可上传 TXT、MD、PDF、DOCX、PNG、JPG、JPEG，单个文件最多 10 MiB。预览最多保留前 12000 字，超出后请分段处理。
2. 在「分析报告」[选择摘录并检查发送全文](consent.png)。材料默认不勾选，可以手动修改或遮盖常见隐私信息。内容变更后重新确认授权。生成后查看[电脑端报告](report.png)或[移动端报告](mobile-report.png)，点分析中的编号核对来源。
3. 在「找律师」[核对咨询摘要和展示范围](handoff.png)。案情摘要和诉求可以修改，联系方式需要另填。材料原件、摘录和分析报告不会自动附上。发布后在「我的律师咨询」查看进度，认领前可[确认撤回](cancel.png)。撤回保留咨询记录。
4. 审核中的律师只看到[类别和地区](pending.png)。认证律师从「案源广场」认领后选择「转为案件」，进入[案件工作台](lawyer.png)。转档带入发布的标题、类别和摘要，并关联案源编号。再次操作打开同一案件。
5. 在工作台[管理期限](lawyer-tasks.png)，或[用摘要预填意见书](lawyer-draft.png)。预填只更新表单，生成草稿需要另行确认。[查看手机端工作台](lawyer-mobile.png)。

## 数据边界

| 操作 | 处理与保存 |
| --- | --- |
| 材料识别 | 文件上传至应用服务器，服务端本地解析或运行 RapidOCR。预览不写入案件或知识库，上传组件可能临时缓冲文件。确认后保存名称、摘录和识别信息，不留原件。 |
| 分析报告 | 本次确认的文字连同检索的法规依据用于云端分析。若没有可用依据、引用校验未通过或生成失败，不保存报告。删除摘录和删除已有报告互相独立。 |
| 发布与撤回 | 发布后认证律师可浏览开放咨询。所内分享与主动推送默认关闭。普通用户不能浏览他人的开放咨询。管理账号保留管理权限。删除私人案件不会撤回咨询。 |
| 信息核对 | 自动遮盖仅覆盖部分格式，姓名、住址、地区栏中的详细地址等仍需逐项核对。请使用虚构数据体验。站内信和中间号沿用演示功能。 |

## 本地验收记录

- 前端类型检查和生产构建通过。Edge 浏览器使用 1366 × 820 和 390 × 844 视口，配合本地 FastAPI、内存数据库、模拟登录、检索结果和模型回复。实测未选材料未进入分析请求，修改发布内容后授权重置，撤回后广场不再列出，重复转档未新增案件。办案备注、期限逾期与完成、筛选、结案和重新开启均已验证。
- 本机项目虚拟环境已安装 RapidOCR。中文 PNG、JPEG 和扫描 PDF 实测识别出日期及金额。后端使用项目的 `.venv` 启动并启用 `OCR_ENABLED=true`。独立运行的全局 Python 可能缺少依赖。
- 13 个后端测试文件共 202 项通过。Starlette 测试客户端有一条关于 httpx 的弃用警告。未使用真实 MySQL、云模型或真实律师账号，未评估法律意见质量。多进程部署前，重复建档仍需数据库级唯一性保障。
- 接口兼容性变更涉及 `POST /api/leads`。调用方须显式传入布尔值 `publish: true` 才会发布，省略时保存草稿。旧客户端需检查此字段。

在项目根目录运行离线回归。

```powershell
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider backend/tests/test_personal_case_acceptance.py backend/tests/test_personal_matter.py backend/tests/test_product_acceptance.py backend/tests/test_smart_guidance.py backend/tests/test_rag.py backend/tests/test_m1_rag.py backend/tests/test_m2_risk_slots.py backend/tests/test_router.py backend/tests/test_article_match.py backend/tests/test_lexical_kb.py backend/tests/test_material_analysis_acceptance.py backend/tests/test_personal_services.py backend/tests/test_lead_privacy.py -q
```
