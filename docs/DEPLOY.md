# 本机开发、检索评测与 Compose

所有命令从含 `requirements.txt`、`frontend` 和 `backend` 的仓库根目录执行。示例使用 PowerShell。部署前请区分业务库、一次性测试库和演示索引。

## 本机开发

准备 Python 3.11、Node.js 24、pnpm 9.15.0 和 MySQL 8。若没有 pnpm，可用 `npm install --global pnpm@9.15.0`。首次安装执行以下步骤。

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
pnpm --dir frontend install --frozen-lockfile --ignore-workspace
```

已有 MySQL 时，在 `.env` 填写 `MYSQL_HOST`、`MYSQL_PORT`、`MYSQL_USER`、`MYSQL_PASSWORD`、`MYSQL_DATABASE`。账号需要能在目标库建表并更新结构。使用本项目提供的本地演示 MySQL 时，保留示例的连接参数并运行 `docker compose --env-file .env -f deploy/docker-compose.yml up -d mysql`。两者选一种，避免占用同一端口。

真实生成需要在后端填写 `DEEPSEEK_API_KEY`。不要把密钥放在前端变量里。离线测试和启发式检索评测均可留空。先启动后端，再在另一个终端启动前端。

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

```powershell
npm --prefix frontend run dev
```

访问 [Vite 开发页](http://127.0.0.1:5173/)，请求自动代理到 8000。也可先执行 `npm --prefix frontend run build`，再启动或重启后端，通过 [API 根路径](http://127.0.0.1:8000/) 加载静态文件。

- [健康诊断](http://127.0.0.1:8000/api/health) 保持 HTTP 200。检查 `status`、`mysql`、`schema_ready` 和实际的 `vector_backend`。
- [就绪探针](http://127.0.0.1:8000/api/ready) 在建表成功且数据库可连接时返回 200，否则返回 503。若启动时建表失败，修复连接或权限后重启 API。该探针不检查生成服务或本地模型。

## 离线检查和独立数据库回归

```powershell
.\.venv\Scripts\python.exe scripts/check.py
```

检查依次核对管理接口类型、运行离线 pytest、前端 Node 测试、TypeScript 检查和 Vite 生产构建。修改后台响应模型后，运行 `python scripts/generate_admin_types.py` 并检查 `frontend/src/api/admin.generated.ts` 的差异。命令读取应用的 OpenAPI 定义，无需启动服务或连接数据库。任何一步失败即停止。GitHub Actions 在拉取请求或手动触发时还会启动一次性 MySQL，运行集成测试。

集成测试会创建用户、写入记录并恢复数据库快照。请在单独的终端中将 `MYSQL_HOST`、`MYSQL_PORT`、`MYSQL_USER`、`MYSQL_PASSWORD` 指向隔离的 MySQL 实例，账号只授予一次性库的权限。保留 `MYSQL_DATABASE` 作为原业务库名用于防误写检查，另设测试库名。未提供测试库时会跳过相关用例，同名时会失败。

```powershell
$env:TEST_MYSQL_DATABASE = 'test_legal_rag'
.\.venv\Scripts\python.exe -B -m pytest backend/tests -m mysql -q --tb=short
```

## 本地向量与独立评测

公开法条和演示资料分别建库。选编的下载、校验与查询见[公开法条选编](PUBLIC_LAWS.md)。以下流程使用演示资料，显式设置词面检索目录以匹配向量索引。

查询不自动下载模型。默认配置 `BAAI/bge-small-zh-v1.5` 使用 `Qdrant/bge-small-zh-v1.5` 的 ONNX 快照。若已有缓存，可跳过下载。在允许联网的环境中，首次准备默认模型可执行以下命令。固定到本次验证的版本，避免影响其他模型。

```powershell
.\.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('Qdrant/bge-small-zh-v1.5', cache_dir='data/models', revision='46fbe35fd4374a00fee7de77dfddaeb6dd6a2c59', allow_patterns=['model_optimized.onnx','config.json','tokenizer.json','tokenizer_config.json','special_tokens_map.json'])"
```

应用通过 `data/models/models--Qdrant--bge-small-zh-v1.5/refs/main` 读取当前版本号。按提交号下载可能未写入该引用。仅在首次使用且尚无引用时创建它。

```powershell
$repo = 'data/models/models--Qdrant--bge-small-zh-v1.5'
$rev = '46fbe35fd4374a00fee7de77dfddaeb6dd6a2c59'
if ((Test-Path "$repo/snapshots/$rev/model_optimized.onnx") -and !(Test-Path "$repo/refs/main")) {
    New-Item -ItemType Directory -Force "$repo/refs" | Out-Null
    Set-Content "$repo/refs/main" $rev -Encoding ascii -NoNewline
}
```

检查 `snapshots/<版本号>/` 下的上述五个文件均可读取。Windows 无法读取 WSL 创建的链接时，可在能读取原件的环境中把这五个文件作为普通文件复制到 `data/models/windows/models--Qdrant--bge-small-zh-v1.5/<版本号>/`，保留原缓存。应用优先读取原快照。更换模型后使用新索引目录重新入库并重启服务。

另开终端执行以下命令，使用新的临时目录，避免混入业务索引。前两条配置限制重排与模型加载在本地进行。

```powershell
$env:RERANK_MODE = 'heuristic'
$env:HF_HUB_OFFLINE = '1'
$env:KB_SOURCE_DIR = (Resolve-Path data/kb/eval_core).Path
$env:VECTOR_STORE_DIR = Join-Path $env:TEMP ("legal-eval-" + [guid]::NewGuid())
.\.venv\Scripts\python.exe scripts/ingest_eval_core.py
if ($LASTEXITCODE -eq 0) {
    .\.venv\Scripts\python.exe scripts/run_eval_citations.py --mode retrieval --top-k 3 --require-vector --out "$env:VECTOR_STORE_DIR/top3.json"
}
```

没有模型时可用 `python scripts/run_eval_citations.py --mode lexical` 单测词面基线。更多口径见[评测技能](../.agents/skills/legal-rag-eval/SKILL.md)。如需让演示服务使用新索引，在同一终端启动 API。避免多个进程同时写入同一个索引目录。

## 索引版本与恢复

索引仍由 `VECTOR_STORE_DIR` 指定。每次保存都会创建 `versions/<版本号>/`，包含 `vectors.npy`、`meta.jsonl` 和 `manifest.json`。清单记录嵌入模型标识、维度、片段数及两个文件的 SHA-256。写入后重新读取校验，通过后再原子替换根目录的 `CURRENT.json`。查询读取当前版本，发现损坏会报错，不会自动恢复旧内容。

- **兼容性**。原目录下的双文件可以直接读取。首次修改或创建备份时建立版本目录，旧双文件保留在原位。旧格式没有模型标识和校验值，迁移前请核对原模型。版本切换后，旧工具直接读取根目录文件可能得到过期数据，请通过 `get_store()` 访问。
- **空间与并发**。一个目录只允许一个写入进程。每次保存保留当前和上一版，写入期间还需要一份新版本的空间。初始旧文件、意外中断留下的未引用目录与历史备份可能额外占用磁盘。目录入库以 1,024 个片段为默认批量，超长单篇独立提交。解析和嵌入失败会单独记到对应文件，保存失败会标记当前整批失败，已提交批次保留。单文件上传仍即时保存。上传和删除涉及历史版本，回退可能使已删除片段重新出现。
- **查看**。在与目标环境相同的模型及索引配置下执行 `python scripts/index_version.py`。先核对打印出的目录、`active` 和 `previous`，再检查维度和数量。脚本默认只读。
- **回退**。停止 API 和入库进程，保留当前目录副本。执行 `python scripts/index_version.py --rollback <previous的值>`。只有指定的上一版本与指针记录一致且校验成功时才切换。再次查看并重启 API，核对文档列表、样本查询和效力提示。该命令只切换索引，不修改数据库或上传目录。
- **恢复快照**。暂停写入，在后台选择对应快照。新快照只归档当前完整版本，继续支持旧快照的扁平双文件。恢复会先解压到临时目录并校验，再更换索引、同名上传文件和业务表。数据库恢复抛出异常时程序尝试回退指针和上传文件。若进程在跨资源恢复期间中断，仍需在维护窗口核对三处状态，必要时重放完整备份。

## Compose 全栈演示

```powershell
docker compose --env-file .env -f deploy/docker-compose.yml config --services
docker compose --env-file .env -f deploy/docker-compose.yml up -d --build
docker compose --env-file .env -f deploy/docker-compose.yml ps
docker compose --env-file .env -f deploy/docker-compose.yml down
```

前三条分别检查配置、启动和查看状态，最后一条用于结束演示，保留命名卷。Web 使用 [8081](http://127.0.0.1:8081/)，API 8000，MySQL 3306。API 使用容器内 MySQL 地址和挂载的 `data/`。Compose 仅向容器传递清单中声明的设置。默认数据库口令与端口映射仅适合隔离开发环境，公开部署前需单独配置凭据和访问范围。

旧 Qdrant 卷保留。需要单独使用该服务时执行 `docker compose --env-file .env -f deploy/docker-compose.yml --profile qdrant up -d qdrant`。API 目前仍使用本地文件索引。

## 联调抽查

用虚构信息检查注册、个人案件保存与会话隔离。检查法规搜索的依据、效力提示和无依据时的反馈。再用不同权限的测试账号检查律师审核与管理菜单。备份恢复仅在隔离环境演练，操作时暂停写入。恢复会覆盖同名文件和对应业务表，无法跨文件系统与 MySQL 统一回滚。
