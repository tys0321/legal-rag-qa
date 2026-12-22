# 法律知识问答项目协作约定

从本目录运行命令。外层 `leqal` 与当前目录各有自己的 Git 仓库，产品改动以本仓库的 `git status` 为准。开始前检查现有改动，保留尚未提交的新文件和用户工作。

## 先找对应实现

- 启动与配置看 `backend/app/main.py`、`backend/app/core/config.py` 和 `deploy/`。部署方式见 `docs/DEPLOY.md`。旧里程碑说明只反映当时实现。
- 后端请求从 `api/` 经 `schemas/` 进入 `services/` 和 `repositories/`。咨询从 `chat_service.py` 进入 `rag.py`。个人案件的分析、材料和追问各有独立服务。
- 前端从 `frontend/src/App.tsx` 进入 `components/MainView.tsx`。API 契约在 `api/client.ts`、`api/types.ts`。个人版默认法律主题，`?design=ink` 和 `?design=classic` 用于兼容。按角色加载的界面不能替代服务端权限判断。

## 验证与交付

- 管理后台的权限导航和各面板在 `frontend/src/components/admin/`。已接入生成的响应类型由 `python scripts/generate_admin_types.py` 更新。索引改动请用临时目录跑 `backend/tests/test_index_versions.py` 和 `backend/tests/test_snapshot.py`，回退步骤见部署说明。

- 使用项目 Python 运行 `python scripts/check.py`，覆盖离线后端、前端测试、类型检查和构建。小改动可以先跑相关测试。MySQL 集成测试会写记录和恢复快照，仅在独立测试库上按部署说明执行。
- 法规召回或引用变动参照 `.agents/skills/legal-rag-eval/SKILL.md`。区分法名命中、引用校验和真实生成质量。保留无依据时的降级、效力待核实和逐次授权行为。
- UI 改动验证涉及的角色、窄屏与桌面。用虚构案件，核对操作结果、失败反馈和未保存输入。不要将真实案件、配置、上传材料或数据库备份放进截图、日志或版本库。
- 并行任务按互不重叠的文件分工，最后由一个人构建共享的 `frontend/dist` 并复测。简单任务直接完成。交付时说明实际验证范围、未执行项及影响部署或数据的选择。
